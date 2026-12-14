"""Проверка переключения сцен OBS через obs-websocket.

Использование:
    python obs_check.py            # проверить список сцен
    python obs_check.py cycle      # прогнать цикл хоткеев clicker_scene_next/prev

Пароль и порт берутся из конфига obs-websocket.
"""

import base64
import ctypes
import hashlib
import json
import os
import sys
import time

import websocket

USER32 = ctypes.windll.user32
VK_PRIOR = 0x21  # PageUp
VK_NEXT = 0x22  # PageDown


def tap_key(vk):
    USER32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.03)
    USER32.keybd_event(vk, 0, 2, 0)  # KEYEVENTF_KEYUP

CONFIG_PATH = os.path.join(
    os.environ.get("APPDATA", ""),
    "obs-studio",
    "plugin_config",
    "obs-websocket",
    "config.json",
)


def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    return cfg.get("server_port", 4455), cfg.get("server_password", "")


class ObsClient:
    def __init__(self):
        port, password = load_config()
        self.ws = websocket.create_connection(
            f"ws://127.0.0.1:{port}", timeout=10, enable_multithread=True
        )
        hello = json.loads(self.ws.recv())
        data = hello.get("d", {})
        auth = None
        auth_info = data.get("authentication")
        if auth_info:
            salt = auth_info["salt"]
            challenge = auth_info["challenge"]
            secret = base64.b64encode(
                hashlib.sha256((password + salt).encode("utf-8")).digest()
            ).decode("ascii")
            auth = base64.b64encode(
                hashlib.sha256((secret + challenge).encode("utf-8")).digest()
            ).decode("ascii")

        payload = {"op": 1, "d": {"rpcVersion": 1}}
        if auth:
            payload["d"]["authentication"] = auth
        self.ws.send(json.dumps(payload))

        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("op") == 2:
                break
        self._seq = 0

    def request(self, request_type, request_data=None):
        self._seq += 1
        request_id = f"req-{self._seq}"
        payload = {
            "op": 6,
            "d": {
                "requestType": request_type,
                "requestId": request_id,
                "requestData": request_data or {},
            },
        }
        self.ws.send(json.dumps(payload))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("op") != 7:
                continue
            d = msg.get("d", {})
            if d.get("requestId") != request_id:
                continue
            status = d.get("requestStatus", {})
            if not status.get("result"):
                raise RuntimeError(
                    f"{request_type} failed: {status.get('code')} {status.get('comment')}"
                )
            return d.get("responseData", {})

    def scene_list(self):
        data = self.request("GetSceneList")
        names = [item["sceneName"] for item in data.get("scenes", [])]
        current = data.get("currentProgramSceneName") or data.get("sceneName")
        return names, current

    def current_scene(self):
        data = self.request("GetCurrentProgramScene")
        return data.get("currentProgramSceneName") or data.get("sceneName")

    def trigger(self, hotkey_name):
        self.request("TriggerHotkeyByName", {"hotkeyName": hotkey_name})

    def close(self):
        self.ws.close()


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "list"
    client = ObsClient()
    try:
        names, current = client.scene_list()
        print("Сцены OBS (порядок из websocket):")
        for name in names:
            print(f"  - {name}")
        print(f"Текущая сцена: {current}")

        if mode == "cycle":
            print("\n--- вперёд x6 (hotkey через websocket) ---")
            for _ in range(6):
                client.trigger("clicker_scene_next")
                time.sleep(0.35)
                print("  ->", client.current_scene())
            print("\n--- назад x3 (hotkey через websocket) ---")
            for _ in range(3):
                client.trigger("clicker_scene_prev")
                time.sleep(0.35)
                print("  ->", client.current_scene())

        if mode == "keys":
            print("\n--- вперёд x6 (реальные клавиши PageDown) ---")
            for _ in range(6):
                tap_key(VK_NEXT)
                time.sleep(0.45)
                print("  ->", client.current_scene())
            print("\n--- назад x3 (реальные клавиши PageUp) ---")
            for _ in range(3):
                tap_key(VK_PRIOR)
                time.sleep(0.45)
                print("  ->", client.current_scene())
    finally:
        client.close()


if __name__ == "__main__":
    main()
