--[[
  Переключение сцен OBS кликером-презентером.

  Регистрирует два хоткея:
    * clicker_scene_next — следующая сцена (по умолчанию PageDown)
    * clicker_scene_prev — предыдущая сцена (по умолчанию PageUp)

  Сцены листаются по кругу в порядке списка сцен OBS.
  Привязки клавиш хранятся в настройках скрипта; поменять их можно в
  OBS: Настройки -> Горячие клавиши ("Кликер: следующая сцена" /
  "Кликер: предыдущая сцена").
]]

obs = obslua

local HOTKEY_NEXT = "clicker_scene_next"
local HOTKEY_PREV = "clicker_scene_prev"

local next_hotkey_id = obs.OBS_INVALID_HOTKEY_ID
local prev_hotkey_id = obs.OBS_INVALID_HOTKEY_ID

-- Возвращает список имён сцен в порядке списка сцен OBS.
local function get_scene_names()
	local names = {}
	local scenes = obs.obs_frontend_get_scenes()
	if scenes ~= nil then
		for _, scene in ipairs(scenes) do
			local name = obs.obs_source_get_name(scene)
			if name ~= nil and name ~= "" then
				names[#names + 1] = name
			end
		end
		obs.source_list_release(scenes)
	end
	return names
end

local function switch_scene(step)
	local names = get_scene_names()
	local count = #names
	if count == 0 then
		return
	end

	local current = obs.obs_frontend_get_current_scene()
	local current_name = nil
	if current ~= nil then
		current_name = obs.obs_source_get_name(current)
		obs.obs_source_release(current)
	end

	local index = nil
	if current_name ~= nil then
		for i = 1, count do
			if names[i] == current_name then
				index = i
				break
			end
		end
	end

	local target_index
	if index == nil then
		if step > 0 then
			target_index = 1
		else
			target_index = count
		end
	else
		target_index = ((index - 1 + step) % count) + 1
	end

	local target_name = names[target_index]
	if target_name == nil then
		return
	end

	local source = obs.obs_get_source_by_name(target_name)
	if source ~= nil then
		obs.obs_frontend_set_current_scene(source)
		obs.obs_source_release(source)
	end
end

local function on_hotkey_next(pressed)
	if pressed then
		switch_scene(1)
	end
end

local function on_hotkey_prev(pressed)
	if pressed then
		switch_scene(-1)
	end
end

local function load_hotkey_binding(hotkey_id, settings, key)
	local array = obs.obs_data_get_array(settings, key)
	if array ~= nil then
		obs.obs_hotkey_load(hotkey_id, array)
		obs.obs_data_array_release(array)
	end
end

local function save_hotkey_binding(hotkey_id, settings, key)
	local array = obs.obs_hotkey_save(hotkey_id)
	if array ~= nil then
		obs.obs_data_set_array(settings, key, array)
		obs.obs_data_array_release(array)
	end
end

function script_description()
	return "Переключение сцен по кругу кликером-презентером.\n\n" ..
		"Регистрирует горячие клавиши «Кликер: следующая сцена» и " ..
		"«Кликер: предыдущая сцена». По умолчанию это PageDown и PageUp — " ..
		"их обычно и присылают кнопки вперёд/назад у презентеров."
end

function script_load(settings)
	next_hotkey_id = obs.obs_hotkey_register_frontend(
		HOTKEY_NEXT, "Кликер: следующая сцена", on_hotkey_next)
	prev_hotkey_id = obs.obs_hotkey_register_frontend(
		HOTKEY_PREV, "Кликер: предыдущая сцена", on_hotkey_prev)

	load_hotkey_binding(next_hotkey_id, settings, HOTKEY_NEXT)
	load_hotkey_binding(prev_hotkey_id, settings, HOTKEY_PREV)
end

function script_save(settings)
	save_hotkey_binding(next_hotkey_id, settings, HOTKEY_NEXT)
	save_hotkey_binding(prev_hotkey_id, settings, HOTKEY_PREV)
end

function script_unload()
	if next_hotkey_id ~= obs.OBS_INVALID_HOTKEY_ID then
		obs.obs_hotkey_unregister(next_hotkey_id)
		next_hotkey_id = obs.OBS_INVALID_HOTKEY_ID
	end
	if prev_hotkey_id ~= obs.OBS_INVALID_HOTKEY_ID then
		obs.obs_hotkey_unregister(prev_hotkey_id)
		prev_hotkey_id = obs.OBS_INVALID_HOTKEY_ID
	end
end
