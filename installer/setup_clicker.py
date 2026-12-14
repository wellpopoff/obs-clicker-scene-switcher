#!/usr/bin/env python3
"""Установщик «Кликер сцен OBS» для Windows.

Кладёт Lua-скрипт в конфиг OBS и прописывает его в коллекции сцен
с привязками PageDown (вперёд) / PageUp (назад).

Запуск без параметров открывает графический интерфейс. Для тестов и
автоматизации есть CLI-режим:

    setup_clicker.py --config-dir <путь> --all --install --no-gui
    setup_clicker.py --config-dir <путь> --all --uninstall --no-gui

Сборка exe: см. build.ps1 рядом с этим файлом.
"""

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime

APP_TITLE = "Кликер сцен OBS — установка"
APP_VERSION = "1.1.0"

SCRIPT_FILENAME = "obs-scene-cycle.lua"
HOTKEY_NEXT = "clicker_scene_next"
HOTKEY_PREV = "clicker_scene_prev"

DEFAULT_BINDINGS = {
	HOTKEY_NEXT: [{"key": "OBS_KEY_PAGEDOWN"}],
	HOTKEY_PREV: [{"key": "OBS_KEY_PAGEUP"}],
}

CREATE_NO_WINDOW = 0x08000000


# --------------------------------------------------------------------------
# Пути и файлы
# --------------------------------------------------------------------------

def script_source_path(explicit=None):
	if explicit:
		return explicit
	base = getattr(sys, "_MEIPASS", None)
	candidates = []
	if base:
		candidates.append(os.path.join(base, SCRIPT_FILENAME))
	here = os.path.dirname(os.path.abspath(__file__))
	candidates.append(os.path.join(here, SCRIPT_FILENAME))
	candidates.append(os.path.join(here, "..", SCRIPT_FILENAME))
	candidates.append(os.path.join(here, "..", "src", SCRIPT_FILENAME))
	for path in candidates:
		if os.path.isfile(path):
			return os.path.abspath(path)
	raise FileNotFoundError("Не найден файл скрипта " + SCRIPT_FILENAME)


def read_text(path):
	with open(path, "r", encoding="utf-8-sig") as fh:
		return fh.read()


def write_text_atomic(path, text):
	os.makedirs(os.path.dirname(path), exist_ok=True)
	fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=os.path.dirname(path))
	os.close(fd)
	try:
		with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
			fh.write(text)
		os.replace(tmp, path)
	except Exception:
		if os.path.exists(tmp):
			os.remove(tmp)
		raise


def load_json(path):
	with open(path, "r", encoding="utf-8-sig") as fh:
		return json.load(fh)


def save_json(path, data):
	text = json.dumps(data, ensure_ascii=False, indent=4)
	write_text_atomic(path, text)


def make_backup(path):
	stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
	dst = "{}.bak-{}".format(path, stamp)
	counter = 1
	while os.path.exists(dst):
		dst = "{}.bak-{}-{}".format(path, stamp, counter)
		counter += 1
	# copyfile, а не copy2: бэкап не должен унаследовать read-only атрибут.
	shutil.copyfile(path, dst)
	try:
		os.chmod(dst, 0o666)
	except OSError:
		pass
	return dst


def is_obs_config(path):
	"""Похоже ли папка на конфиг obs-studio (user.ini/global.ini/сцены)."""
	if not path or not os.path.isdir(path):
		return False
	return (
		os.path.isfile(os.path.join(path, "user.ini"))
		or os.path.isfile(os.path.join(path, "global.ini"))
		or os.path.isdir(os.path.join(path, "basic", "scenes"))
		or os.path.isdir(os.path.join(path, "basic", "profiles"))
	)


PORTABLE_MARKERS = (
	"portable_mode",
	"obs_portable_mode",
	"portable_mode.txt",
	"obs_portable_mode.txt",
)


def is_portable_root(root):
	"""Есть ли в папке OBS маркер портативного режима."""
	for base in (root, os.path.join(root, "bin", "64bit")):
		for marker in PORTABLE_MARKERS:
			if os.path.isfile(os.path.join(base, marker)):
				return True
	return False


def read_ini(path):
	import configparser
	parser = configparser.ConfigParser(strict=False, interpolation=None)
	try:
		parser.read(path, encoding="utf-8-sig")
	except Exception:
		return None
	return parser


def resolve_paths(global_ini, default_parent):
	"""Считает config_dir/scenes_dir по global.ini -> [Locations].

	OBS 33 хранит в [Locations] родительские папки (например,
	%APPDATA%\\Roaming), а не сами папки obs-studio.
	"""
	cfg_parent = default_parent
	scenes_parent = default_parent
	profiles_parent = default_parent

	if global_ini and os.path.isfile(global_ini):
		parser = read_ini(global_ini)
		if parser is not None and parser.has_section("Locations"):
			cfg_parent = parser.get("Locations", "Configuration", fallback=cfg_parent) or cfg_parent
			scenes_parent = parser.get(
				"Locations", "SceneCollections", fallback=cfg_parent) or cfg_parent
			profiles_parent = parser.get(
				"Locations", "Profiles", fallback=cfg_parent) or cfg_parent

	return {
		"config_dir": os.path.abspath(os.path.join(cfg_parent, "obs-studio")),
		"scenes_dir": os.path.abspath(
			os.path.join(scenes_parent, "obs-studio", "basic", "scenes")),
		"profiles_dir": os.path.abspath(
			os.path.join(profiles_parent, "obs-studio", "basic", "profiles")),
	}


def candidate_global_inis():
	"""Где OBS может держать global.ini ([Locations])."""
	candidates = []
	appdata = os.environ.get("APPDATA")
	if appdata:
		candidates.append(os.path.join(appdata, "obs-studio", "global.ini"))
	for root in find_obs_roots():
		if is_portable_root(root):
			candidates.append(os.path.join(root, "config", "obs-studio", "global.ini"))
	unique = []
	seen = set()
	for path in candidates:
		key = os.path.normcase(os.path.abspath(path))
		if key not in seen:
			seen.add(key)
			unique.append(path)
	return unique


def paths_from_config_dir(config_dir):
	"""Собирает пути по папке конфига, учитывая нестандартные Locations."""
	config_dir = os.path.abspath(config_dir)
	# Если пользователь выбрал ...\basic\scenes, поднимаемся до конфига.
	if (os.path.basename(config_dir).lower() == "scenes"
			and os.path.basename(os.path.dirname(config_dir)).lower() == "basic"):
		config_dir = os.path.dirname(os.path.dirname(config_dir))

	local_ini = os.path.join(config_dir, "global.ini")
	ini_candidates = []
	if os.path.isfile(local_ini):
		ini_candidates.append(local_ini)
	for path in candidate_global_inis():
		if os.path.normcase(path) not in [os.path.normcase(x) for x in ini_candidates]:
			ini_candidates.append(path)

	paths = None
	if os.path.isfile(local_ini):
		# Локальный global.ini авторитетен (в т.ч. когда Configuration вынесен).
		resolved = resolve_paths(local_ini, os.path.dirname(config_dir))
		if os.path.isdir(resolved["config_dir"]):
			paths = resolved

	if paths is None:
		for global_ini in ini_candidates:
			if os.path.normcase(global_ini) == os.path.normcase(local_ini):
				continue
			if not os.path.isfile(global_ini):
				continue
			resolved = resolve_paths(global_ini, os.path.dirname(config_dir))
			# Нелокальный global.ini используем, только если он указывает
			# на выбранный конфиг.
			if os.path.normcase(resolved["config_dir"]) == os.path.normcase(config_dir):
				paths = resolved
				break

	if paths is None:
		paths = {
			"config_dir": config_dir,
			"scenes_dir": os.path.join(config_dir, "basic", "scenes"),
			"profiles_dir": os.path.join(config_dir, "basic", "profiles"),
		}

	# Если по Locations папка сцен не существует, но рядом есть basic/scenes —
	# используем локальную (старые версии/нестандартная миграция).
	if not os.path.isdir(paths["scenes_dir"]):
		local_scenes = os.path.join(config_dir, "basic", "scenes")
		if os.path.isdir(local_scenes):
			paths["scenes_dir"] = local_scenes
	return paths


def is_scenes_dir(path):
	return (os.path.basename(path).lower() == "scenes"
			and os.path.basename(os.path.dirname(path)).lower() == "basic")


def config_dir_from_selection(path):
	"""Принимает папку конфига, OBS, basic/scenes или config-подпапку."""
	if not path:
		return None
	path = os.path.abspath(path)

	# Выбрали папку со сценами: конфиг может лежать в другом месте
	# (нестандартные [Locations]), поэтому ищем по известным установкам.
	if is_scenes_dir(path):
		for item in discover_installations():
			if os.path.normcase(item["scenes_dir"]) == os.path.normcase(path):
				return item["config_dir"]
		# Конфиг от перемещённой папки сцен не угадываем.
		return None

	config_dir = paths_from_config_dir(path)["config_dir"]
	if is_obs_config(config_dir):
		return config_dir

	candidates = [
		path,
		os.path.join(path, "obs-studio"),
		os.path.join(path, "config", "obs-studio"),
		os.path.join(path, "config"),
	]
	for candidate in candidates:
		if is_obs_config(candidate):
			return os.path.abspath(candidate)

	if is_portable_root(path):
		candidate = os.path.join(path, "config", "obs-studio")
		if os.path.isdir(candidate):
			return candidate
	return None


def obs_running():
	try:
		out = subprocess.check_output(
			["tasklist", "/FI", "IMAGENAME eq obs64.exe", "/NH"],
			creationflags=CREATE_NO_WINDOW,
			text=True,
			errors="ignore",
		)
		return "obs64.exe" in out.lower()
	except Exception:
		return False


def find_obs_roots():
	"""Возможные папки установки OBS (для портативного режима и запуска)."""
	roots = []

	def add(value):
		if not value:
			return
		value = str(value).strip().strip('"')
		if not value:
			return
		low = value.lower()
		if low.endswith("obs64.exe"):
			value = os.path.dirname(value)
		if os.path.isdir(value):
			roots.append(os.path.abspath(value))

	try:
		import winreg
		keys = [
			(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\OBS Studio"),
			(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\OBS Studio"),
			(winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\OBS Studio"),
		]
		for hive, sub in keys:
			try:
				with winreg.OpenKey(hive, sub) as key:
					for name in ("InstallLocation", "DisplayIcon", "UninstallString"):
						try:
							value, _ = winreg.QueryValueEx(key, name)
							add(value)
						except OSError:
							pass
			except OSError:
				pass
	except Exception:
		pass

	add(os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "obs-studio"))
	add(os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "obs-studio"))

	# уникализируем
	result = []
	seen = set()
	for root in roots:
		key = os.path.normcase(root)
		if key not in seen:
			seen.add(key)
			result.append(root)
	return result


def find_obs_exe():
	for root in find_obs_roots():
		for rel in (("bin", "64bit", "obs64.exe"), ("obs64.exe",)):
			path = os.path.join(root, *rel)
			if os.path.isfile(path):
				return path
	return None


def discover_installations():
	"""Список найденных конфигураций OBS с учётом [Locations]."""
	result = []

	appdata = os.environ.get("APPDATA")
	if appdata:
		config_dir = os.path.join(appdata, "obs-studio")
		if is_obs_config(config_dir) or os.path.isdir(config_dir):
			paths = paths_from_config_dir(config_dir)
			paths["label"] = "Стандартная установка"
			paths["kind"] = "standard"
			result.append(paths)

	for root in find_obs_roots():
		if not is_portable_root(root):
			continue
		config_dir = os.path.join(root, "config", "obs-studio")
		if not (is_obs_config(config_dir) or os.path.isdir(os.path.dirname(config_dir))):
			continue
		paths = paths_from_config_dir(config_dir)
		paths["label"] = "Портативный режим: " + root
		paths["kind"] = "portable"
		result.append(paths)

	# уникализируем по паре config_dir/scenes_dir
	unique = []
	seen = set()
	for item in result:
		key = (os.path.normcase(item["config_dir"]), os.path.normcase(item["scenes_dir"]))
		if key in seen:
			continue
		seen.add(key)
		unique.append(item)
	return unique


def active_collection_file(config_dir, scenes_dir):
	"""Имя активного файла коллекции из user.ini (или самый свежий json)."""
	ini_path = os.path.join(config_dir, "user.ini")
	if os.path.isfile(ini_path):
		parser = read_ini(ini_path)
		if parser is not None and parser.has_section("Basic"):
			value = parser.get("Basic", "SceneCollectionFile", fallback="").strip()
			if value:
				name = os.path.basename(value)
				if os.path.isfile(os.path.join(scenes_dir, name)):
					return name

	try:
		files = [
			os.path.join(scenes_dir, name)
			for name in os.listdir(scenes_dir)
			if name.lower().endswith(".json") and name.lower() != "scenes.json"
		]
	except OSError:
		return None
	if not files:
		return None
	files.sort(key=os.path.getmtime, reverse=True)
	return os.path.basename(files[0])


def basename_of_entry(entry):
	path = str(entry.get("path", "")).replace("\\", "/")
	return path.rsplit("/", 1)[-1].lower()


def entry_is_ours(entry):
	return isinstance(entry, dict) and basename_of_entry(entry) == SCRIPT_FILENAME.lower()


def collection_has_script(data):
	modules = data.get("modules")
	if not isinstance(modules, dict):
		return False
	scripts = modules.get("scripts-tool")
	if not isinstance(scripts, list):
		return False
	return any(entry_is_ours(item) for item in scripts)


def list_collections(scenes_dir, active_file):
	items = []
	try:
		names = sorted(os.listdir(scenes_dir))
	except OSError as exc:
		raise RuntimeError("Не удалось прочитать папку со сценами: {}".format(exc))

	for name in names:
		if not name.lower().endswith(".json") or name.lower() == "scenes.json":
			continue
		path = os.path.join(scenes_dir, name)
		try:
			data = load_json(path)
		except Exception:
			continue
		if not isinstance(data, dict):
			continue
		collection_name = data.get("name") or os.path.splitext(name)[0]
		if not isinstance(collection_name, str):
			collection_name = str(collection_name)
		scenes = [
			source.get("name", "")
			for source in data.get("sources", [])
			if isinstance(source, dict) and source.get("id") == "scene"
		]
		items.append({
			"file": name,
			"path": path,
			"name": collection_name,
			"scenes": scenes,
			"installed": collection_has_script(data),
			"active": name == active_file,
		})
	items.sort(key=lambda item: (not item["active"], item["name"].lower()))
	return items


# --------------------------------------------------------------------------
# Установка / удаление
# --------------------------------------------------------------------------

def default_settings():
	return {
		HOTKEY_NEXT: [{"key": "OBS_KEY_PAGEDOWN"}],
		HOTKEY_PREV: [{"key": "OBS_KEY_PAGEUP"}],
	}


def merged_settings(existing):
	settings = default_settings()
	if isinstance(existing, dict):
		for key, value in existing.items():
			settings[key] = value
	for key, value in default_settings().items():
		settings.setdefault(key, value)
	return settings


def install_into_collection(path, script_path, log):
	data = load_json(path)
	modules = data.get("modules")
	if modules is None:
		modules = {}
		data["modules"] = modules
	if not isinstance(modules, dict):
		raise RuntimeError("Неожиданный формат раздела modules в " + os.path.basename(path))

	scripts = modules.get("scripts-tool")
	if scripts is None:
		scripts = []
		modules["scripts-tool"] = scripts
	if not isinstance(scripts, list):
		raise RuntimeError("Неожиданный формат scripts-tool в " + os.path.basename(path))

	existing_settings = None
	kept = []
	for entry in scripts:
		if entry_is_ours(entry):
			if existing_settings is None and isinstance(entry.get("settings"), dict):
				existing_settings = entry["settings"]
		else:
			kept.append(entry)

	entry = {
		"path": script_path.replace("\\", "/"),
		"settings": merged_settings(existing_settings),
	}
	kept.append(entry)

	changed = kept != scripts
	if not changed:
		log("  {}: запись уже актуальна".format(os.path.basename(path)))
		return False

	backup = make_backup(path)
	modules["scripts-tool"] = kept
	save_json(path, data)

	# Проверяем, что запись действительно сохранилась и читается.
	try:
		check = load_json(path)
	except Exception as exc:
		raise RuntimeError("файл записан, но не читается обратно: {}".format(exc))
	if not collection_has_script(check):
		raise RuntimeError("после записи скрипт не найден в коллекции")

	log("  {}: установлено (бэкап: {})".format(
		os.path.basename(path), os.path.basename(backup)))
	return True


def uninstall_from_collection(path, log):
	data = load_json(path)
	modules = data.get("modules")
	if not isinstance(modules, dict):
		return False
	scripts = modules.get("scripts-tool")
	if not isinstance(scripts, list):
		return False

	kept = [entry for entry in scripts if not entry_is_ours(entry)]
	if len(kept) == len(scripts):
		log("  {}: скрипта не было".format(os.path.basename(path)))
		return False

	backup = make_backup(path)
	modules["scripts-tool"] = kept
	save_json(path, data)
	log("  {}: удалено (бэкап: {})".format(
		os.path.basename(path), os.path.basename(backup)))
	return True


def install(config_dir, collection_paths, lua_source, log):
	if not is_obs_config(config_dir):
		raise RuntimeError("Не найдена конфигурация OBS: " + str(config_dir))

	lua_text = read_text(lua_source)
	dest = os.path.join(config_dir, "scripts", SCRIPT_FILENAME)
	write_text_atomic(dest, lua_text)
	log("Скрипт установлен: {}".format(dest))

	changed = 0
	failures = []
	for path in collection_paths:
		try:
			if install_into_collection(path, dest, log):
				changed += 1
		except Exception as exc:
			failures.append((os.path.basename(path), str(exc)))
			log("  ОШИБКА {}: {}".format(os.path.basename(path), exc))

	log("")
	log("Готово. Коллекций изменено: {}".format(changed))
	log("Запустите OBS и проверьте: Настройки → Горячие клавиши")
	log("  «Кликер: следующая сцена» — PageDown")
	log("  «Кликер: предыдущая сцена» — PageUp")
	return changed, dest, failures


def script_referenced_in(scenes_dir):
	"""Остался ли скрипт хотя бы в одной коллекции папки сцен."""
	try:
		names = os.listdir(scenes_dir)
	except OSError:
		return False
	for name in names:
		if not name.lower().endswith(".json") or name.lower() == "scenes.json":
			continue
		try:
			data = load_json(os.path.join(scenes_dir, name))
		except Exception:
			continue
		if isinstance(data, dict) and collection_has_script(data):
			return True
	return False


def uninstall(config_dir, scenes_dir, collection_paths, remove_script, log):
	changed = 0
	failures = []
	for path in collection_paths:
		try:
			if uninstall_from_collection(path, log):
				changed += 1
		except Exception as exc:
			failures.append((os.path.basename(path), str(exc)))
			log("  ОШИБКА {}: {}".format(os.path.basename(path), exc))

	if remove_script:
		script_path = os.path.join(config_dir, "scripts", SCRIPT_FILENAME)
		if not os.path.isfile(script_path):
			log("Файл скрипта не найден")
		elif script_referenced_in(scenes_dir):
			log("Файл скрипта оставлен: он ещё прописан в других коллекциях сцен")
		else:
			try:
				os.remove(script_path)
				log("Файл скрипта удалён: {}".format(script_path))
			except OSError as exc:
				failures.append((SCRIPT_FILENAME, str(exc)))
				log("  ОШИБКА удаления скрипта: {}".format(exc))

	log("")
	log("Готово. Коллекций изменено: {}".format(changed))
	return changed, failures


# --------------------------------------------------------------------------
# Графический интерфейс
# --------------------------------------------------------------------------

def run_gui(initial_config=None, lua_source=None):
	import tkinter as tk
	from tkinter import ttk, messagebox, filedialog

	if lua_source is None:
		try:
			lua_source = script_source_path()
		except FileNotFoundError as exc:
			messagebox.showerror("Нет скрипта", str(exc))
			return

	try:
		ctypes.windll.shcore.SetProcessDpiAwareness(1)
	except Exception:
		pass

	root = tk.Tk()
	root.title("{} — v{}".format(APP_TITLE, APP_VERSION))
	root.geometry("860x620")
	root.minsize(720, 520)

	style = ttk.Style(root)
	try:
		style.theme_use("vista")
	except tk.TclError:
		pass

	state = {
		"paths": None,
		"detected": [],
		"collections": [],
	}

	pad = {"padx": 10, "pady": 6}

	header = ttk.Label(
		root,
		text="Перенос настройки кликера на этот компьютер",
		font=("Segoe UI", 14, "bold"),
	)
	header.pack(anchor="w", **pad)

	sub = ttk.Label(
		root,
		text="Скрипт прописывается в коллекции сцен OBS с клавишами "
			 "PageDown (вперёд) и PageUp (назад). Перед установкой OBS нужно закрыть.",
		wraplength=820,
	)
	sub.pack(anchor="w", padx=10)

	path_frame = ttk.LabelFrame(root, text="Конфигурация OBS")
	path_frame.pack(fill="x", **pad)

	top_line = ttk.Frame(path_frame)
	top_line.pack(fill="x", padx=8, pady=(8, 2))

	ttk.Label(top_line, text="Профиль:").pack(side="left")

	config_combo = ttk.Combobox(top_line, state="readonly")
	config_combo.pack(side="left", fill="x", expand=True, padx=6)

	details_var = tk.StringVar(value="")
	details = ttk.Label(path_frame, textvariable=details_var, foreground="#555",
						wraplength=800, justify="left")
	details.pack(fill="x", padx=10, pady=(0, 8))

	def refresh_combo():
		labels = [item.get("label", item["config_dir"]) for item in state["detected"]]
		config_combo["values"] = labels
		if labels:
			config_combo.current(0)

	def on_combo(_event=None):
		index = config_combo.current()
		if 0 <= index < len(state["detected"]):
			state["paths"] = state["detected"][index]
			refresh()

	def choose_config():
		initial = os.path.expanduser("~")
		if state["paths"]:
			initial = state["paths"]["config_dir"]
		selected = filedialog.askdirectory(
			title="Выберите папку OBS или её конфиг (obs-studio / config\\obs-studio)",
			initialdir=initial,
		)
		if not selected:
			return
		config = config_dir_from_selection(selected)
		if not config:
			messagebox.showerror(
				"Не найдено",
				"Не удалось найти конфиг OBS в выбранной папке.\n\n"
				"Обычно это %APPDATA%\\obs-studio, а для портативного OBS —\n"
				"папка config\\obs-studio внутри папки OBS.",
			)
			return
		paths = paths_from_config_dir(config)
		paths["label"] = "Выбранная папка"
		paths["kind"] = "manual"
		state["detected"] = [paths]
		refresh_combo()
		state["paths"] = paths
		refresh()

	ttk.Button(top_line, text="Выбрать папку…", command=choose_config).pack(
		side="right")

	config_combo.bind("<<ComboboxSelected>>", on_combo)


	list_frame = ttk.LabelFrame(root, text="Коллекции сцен")
	list_frame.pack(fill="both", expand=True, **pad)

	columns = ("name", "scenes", "status")
	tree = ttk.Treeview(list_frame, columns=columns, show="headings", selectmode="extended", height=7)
	tree.heading("name", text="Коллекция")
	tree.heading("scenes", text="Сцен")
	tree.heading("status", text="Скрипт")
	tree.column("name", width=420)
	tree.column("scenes", width=80, anchor="center")
	tree.column("status", width=120, anchor="center")
	tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)

	scroll = ttk.Scrollbar(list_frame, orient="vertical", command=tree.yview)
	scroll.pack(side="right", fill="y", pady=8, padx=(0, 8))
	tree.configure(yscrollcommand=scroll.set)

	options = ttk.Frame(root)
	options.pack(fill="x", padx=10)
	all_var = tk.BooleanVar(value=False)
	remove_script_var = tk.BooleanVar(value=False)
	ttk.Checkbutton(options, text="Во все коллекции сцен", variable=all_var,
					command=lambda: tree.configure(selectmode="none" if all_var.get() else "extended")
					).pack(side="left")
	ttk.Checkbutton(options, text="При удалении стереть файл скрипта",
					variable=remove_script_var).pack(side="left", padx=20)

	buttons = ttk.Frame(root)
	buttons.pack(fill="x", padx=10, pady=8)

	status_var = tk.StringVar(value="")
	status = ttk.Label(root, textvariable=status_var, foreground="#555")
	status.pack(anchor="w", padx=12)

	log_frame = ttk.LabelFrame(root, text="Журнал")
	log_frame.pack(fill="both", expand=True, **pad)
	log_text = tk.Text(log_frame, height=9, wrap="word", state="disabled")
	log_text.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
	log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=log_text.yview)
	log_scroll.pack(side="right", fill="y", padx=(0, 8), pady=8)
	log_text.configure(yscrollcommand=log_scroll.set)

	def log(message=""):
		log_text.configure(state="normal")
		log_text.insert("end", str(message) + "\n")
		log_text.see("end")
		log_text.configure(state="disabled")
		root.update_idletasks()

	def selected_paths():
		if all_var.get():
			return [item["path"] for item in state["collections"]]
		paths = []
		for item_id in tree.selection():
			paths.append(item_id)  # item id = путь к файлу
		return paths

	def refresh():
		tree.delete(*tree.get_children())
		state["collections"] = []
		paths = state["paths"]
		if not paths:
			details_var.set("Конфиг OBS не найден. Нажмите «Выбрать папку…».")
			status_var.set("Конфиг OBS не найден.")
			return

		config_dir = paths["config_dir"]
		scenes_dir = paths["scenes_dir"]
		details_var.set("Конфиг: {}\nСцены: {}".format(config_dir, scenes_dir))

		if not os.path.isdir(scenes_dir):
			status_var.set("Папка со сценами не найдена: {}".format(scenes_dir))
			return

		try:
			active = active_collection_file(config_dir, scenes_dir)
			items = list_collections(scenes_dir, active)
		except Exception as exc:
			status_var.set("Ошибка чтения коллекций: {}".format(exc))
			return
		state["collections"] = items
		for item in items:
			marker = " (активная)" if item["active"] else ""
			install_mark = "установлен" if item["installed"] else "—"
			tree.insert(
				"",
				"end",
				iid=item["path"],
				values=(item["name"] + marker, len(item["scenes"]), install_mark),
			)
		status_var.set("Коллекций найдено: {}".format(len(items)))
		if items and not tree.selection():
			tree.selection_set(items[0]["path"])

	def ensure_obs_closed():
		if not obs_running():
			return True
		answer = messagebox.askyesno(
			"OBS запущен",
			"OBS Studio сейчас запущен. При выходе он перезапишет файлы "
			"конфигурации, и установка потеряется.\n\n"
			"Закрыть OBS сейчас? (Если он свёрнут в трей, лучше выйти через "
			"значок в трее.)",
		)
		if not answer:
			return False
		subprocess.run(["taskkill", "/IM", "obs64.exe"], creationflags=CREATE_NO_WINDOW)
		for _ in range(20):
			time.sleep(0.25)
			if not obs_running():
				return True
		messagebox.showinfo(
			"OBS всё ещё работает",
			"OBS, вероятно, свёрнут в трей.\n"
			"Щёлкните правой кнопкой по значку OBS рядом с часами и выберите "
			"«Выход», затем повторите установку.",
		)
		return False

	def do_install():
		obs_paths = state["paths"]
		if not obs_paths:
			messagebox.showerror("Нет конфига", "Сначала выберите папку конфигурации OBS.")
			return
		targets = selected_paths()
		if not targets:
			messagebox.showinfo("Коллекции не выбраны", "Выберите хотя бы одну коллекцию сцен.")
			return
		if not ensure_obs_closed():
			return
		log("")
		log("=== Установка ===")
		try:
			changed, dest, failures = install(
				obs_paths["config_dir"], targets, lua_source, log)
		except Exception as exc:
			log("ОШИБКА: {}".format(exc))
			messagebox.showerror("Ошибка установки", str(exc))
			return
		refresh()
		status_var.set("Установлено. Файл скрипта: {}".format(dest))
		if failures:
			messagebox.showwarning(
				"Установлено с ошибками",
				"Не удалось изменить коллекции: {}.\n"
				"Подробности в журнале.\n\n"
				"Успешно изменено: {}.".format(len(failures), changed),
			)
		else:
			messagebox.showinfo(
				"Готово",
				"Скрипт установлен.\n\n"
				"Запустите OBS → Настройки → Горячие клавиши.\n"
				"Там будут строки «Кликер: следующая сцена» (PageDown) и "
				"«Кликер: предыдущая сцена» (PageUp).\n\n"
				"Проверьте кнопки кликера.",
			)

	def do_uninstall():
		obs_paths = state["paths"]
		if not obs_paths:
			messagebox.showerror("Нет конфига", "Сначала выберите папку конфигурации OBS.")
			return
		targets = selected_paths()
		if not targets:
			messagebox.showinfo("Коллекции не выбраны", "Выберите хотя бы одну коллекцию сцен.")
			return
		if not messagebox.askyesno(
			"Удаление",
			"Убрать скрипт из выбранных коллекций сцен?\n"
			"Кнопки кликера перестанут переключать сцены.",
		):
			return
		if not ensure_obs_closed():
			return
		log("")
		log("=== Удаление ===")
		try:
			changed, failures = uninstall(
				obs_paths["config_dir"], obs_paths["scenes_dir"], targets,
				remove_script_var.get(), log)
		except Exception as exc:
			log("ОШИБКА: {}".format(exc))
			messagebox.showerror("Ошибка удаления", str(exc))
			return
		refresh()
		status_var.set("Скрипт удалён из выбранных коллекций.")
		if failures:
			messagebox.showwarning(
				"Удалено с ошибками",
				"Не удалось обработать: {}.\nПодробности в журнале.".format(len(failures)),
			)
		else:
			messagebox.showinfo("Готово", "Скрипт удалён из выбранных коллекций.")

	def do_launch_obs():
		exe = find_obs_exe()
		if not exe:
			messagebox.showinfo("OBS не найден", "Не удалось найти obs64.exe.")
			return
		try:
			subprocess.Popen([exe], cwd=os.path.dirname(exe))
			log("Запуск OBS: {}".format(exe))
		except Exception as exc:
			messagebox.showerror("Ошибка запуска", str(exc))

	ttk.Button(buttons, text="Установить", command=do_install).pack(side="left")
	ttk.Button(buttons, text="Удалить", command=do_uninstall).pack(side="left", padx=8)
	ttk.Button(buttons, text="Обновить список", command=refresh).pack(side="left")
	ttk.Button(buttons, text="Запустить OBS", command=do_launch_obs).pack(side="left", padx=8)
	ttk.Button(buttons, text="Закрыть", command=root.destroy).pack(side="right")

	# Первичное определение конфига
	detected = discover_installations()
	state["detected"] = detected

	if initial_config:
		paths = paths_from_config_dir(initial_config)
		paths["label"] = "Выбранная папка"
		paths["kind"] = "manual"
		state["detected"] = [paths]
		state["paths"] = paths
	elif detected:
		state["paths"] = detected[0]

	refresh_combo()
	refresh()

	if not state["paths"]:
		messagebox.showinfo(
			"Конфиг OBS не найден",
			"Не удалось автоматически найти конфигурацию OBS.\n"
			"Нажмите «Выбрать папку…» и укажите:\n"
			"  • %APPDATA%\\obs-studio — для обычной установки;\n"
			"  • папку config\\obs-studio внутри OBS — для портативной.",
		)

	root.mainloop()


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def run_cli(args):
	log_lines = []

	def log(message=""):
		print(message)
		log_lines.append(str(message))

	config_dir = config_dir_from_selection(args.config_dir) if args.config_dir else None
	if args.config_dir and not config_dir:
		print("Не найден конфиг OBS в указанной папке.", file=sys.stderr)
		return 2

	obs_paths = None
	if config_dir:
		obs_paths = paths_from_config_dir(config_dir)
	else:
		detected = discover_installations()
		obs_paths = detected[0] if detected else None

	if not obs_paths:
		print("Не найден конфиг OBS. Укажите --config-dir.", file=sys.stderr)
		return 2

	log("Конфиг OBS: {}".format(obs_paths["config_dir"]))
	log("Сцены: {}".format(obs_paths["scenes_dir"]))
	if obs_running() and not args.force:
		print("OBS запущен. Закройте его или используйте --force (только для тестовых копий).",
			  file=sys.stderr)
		return 3

	collections = list_collections(
		obs_paths["scenes_dir"],
		active_collection_file(obs_paths["config_dir"], obs_paths["scenes_dir"]),
	)
	if args.all:
		targets = [item["path"] for item in collections]
	else:
		wanted = set(args.collection or [])
		targets = [item["path"] for item in collections
				   if item["file"] in wanted or item["name"] in wanted]
	if not targets:
		print("Коллекции не выбраны/не найдены.", file=sys.stderr)
		return 4

	try:
		failures = []
		if args.uninstall:
			_, failures = uninstall(
				obs_paths["config_dir"], obs_paths["scenes_dir"], targets,
				args.remove_script, log)
		else:
			_, _, failures = install(
				obs_paths["config_dir"], targets, script_source_path(args.lua), log)
		if failures:
			log("Завершено с ошибками: {}".format(len(failures)))
			return 5
	except Exception as exc:
		print("ОШИБКА: {}".format(exc), file=sys.stderr)
		log_lines.append("ОШИБКА: {}".format(exc))
		return 1
	finally:
		if args.log:
			with open(args.log, "w", encoding="utf-8") as fh:
				fh.write("\n".join(log_lines) + "\n")
	return 0


def main():
	parser = argparse.ArgumentParser(description=APP_TITLE)
	parser.add_argument("--config-dir", help="Папка конфига OBS (или папка OBS)")
	parser.add_argument("--collection", action="append", help="Файл или имя коллекции")
	parser.add_argument("--all", action="store_true", help="Все коллекции сцен")
	parser.add_argument("--install", action="store_true", help="Установить (по умолчанию)")
	parser.add_argument("--uninstall", action="store_true", help="Удалить")
	parser.add_argument("--remove-script", action="store_true",
						help="При удалении стереть файл скрипта")
	parser.add_argument("--force", action="store_true",
						help="Не проверять, запущен ли OBS (для тестовых копий)")
	parser.add_argument("--no-gui", action="store_true", help="Без интерфейса")
	parser.add_argument("--lua", help="Путь к Lua-скрипту (по умолчанию встроенный)")
	parser.add_argument("--log", help="Записать журнал в файл")
	parser.add_argument("--version", action="version", version=APP_VERSION)
	args = parser.parse_args()

	cli = args.no_gui or args.install or args.uninstall or args.all or args.collection
	if cli:
		sys.exit(run_cli(args))

	initial = config_dir_from_selection(args.config_dir) if args.config_dir else None
	run_gui(initial_config=initial, lua_source=args.lua)


if __name__ == "__main__":
	main()
