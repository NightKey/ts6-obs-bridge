import asyncio
from asyncio import sleep
from functools import wraps
from json import load
from threading import Thread
from typing import Tuple, List
from os import path
import time
import atexit
from platform import system

from smdb_logger import Logger, LEVEL
from smdb_web_server import KnownError

from modules import Settings, UserStatus, WebUI, Database, OBSConnector, TeamSpeak6Connector, OBSException, \
    TeamSpeakException, show_open_calls

def async_log_wrapped(func):
    @wraps(func)
    async def wrapper(self: 'Bridge', *args, **kwargs):
        self.logger.trace(f"Entering function {func.__name__}")
        try:
            func_result = await func(self, *args, **kwargs)
            self.logger.trace(f"Exiting function {func.__name__}. Result is '{func_result}'")
            return func_result
        except Exception as e:
            self.logger.trace(f"Function {func.__name__} raised an error {e}")
            raise e
    return wrapper

class Bridge:
    settings: Settings
    logger: Logger
    web_ui: WebUI
    database: Database
    obs_connector: OBSConnector
    team_speak_6_connector: TeamSpeak6Connector
    version: str
    stop_event: asyncio.Event = asyncio.Event()
    closed: bool = False

    def __init__(self, logger: Logger, version: str):
        loop = asyncio.new_event_loop()
        self.logger = logger
        self.version = version
        self.database = loop.run_until_complete(
            Database.create(
                logger=Logger(
                    log_to_console=True,
                    use_caller_name=True,
                    use_file_names=True,
                    level=LEVEL.from_string(LEVELS["database"]["level"]),
                    log_file_name="database.log",
                    log_folder=LOG_FOLDER,
                    level_only_valid_for_console=True,
                    max_caller_chain_size=5,
                    max_logfile_lifetime=2,
                    enable_file=LEVELS["database"]["create_file"],
                    enable_color=not windows
                ),
                data_path=DATA_FOLDER
            )
        )
        self.settings = loop.run_until_complete(self.database.get_settings()) or Settings()
        self.init_webui()
        self.obs_connector = OBSConnector(
            logger=Logger(
                log_to_console=True,
                use_caller_name=True,
                use_file_names=True,
                use_log_name=True,
                level=LEVEL.from_string(LEVELS["obs"]["level"]),
                log_file_name="obs.log",
                log_folder=LOG_FOLDER,
                level_only_valid_for_console=True,
                max_caller_chain_size=5,
                max_logfile_lifetime=2,
                enable_file=LEVELS["obs"]["create_file"],
                enable_color=not windows
            )
        )
        self.team_speak_6_connector = TeamSpeak6Connector(
            logger=Logger(
                log_to_console=True,
                use_caller_name=True,
                use_file_names=True,
                use_log_name=True,
                level=LEVEL.from_string(LEVELS["teamspeak"]["level"]),
                log_file_name="teamspeak.log",
                log_folder=LOG_FOLDER,
                level_only_valid_for_console=True,
                max_caller_chain_size=5,
                max_logfile_lifetime=2,
                enable_file=LEVELS["teamspeak"]["create_file"],
                enable_color=not windows
            ),
            version=self.version,
            user_status_changed_callback=self.user_state_changed,
            client_disconnection_callback=self.teamspeak_disconnected
        )

    def init_webui(self) ->  None:
        self.logger.trace("Initializing webui")
        self.web_ui = WebUI(
            logger=Logger(
                log_to_console=True,
                use_caller_name=True,
                use_file_names=True,
                level=LEVEL.from_string(LEVELS["webui"]["level"]),
                log_file_name="webui.log",
                log_folder=LOG_FOLDER,
                level_only_valid_for_console=True,
                max_caller_chain_size=5,
                max_logfile_lifetime=2,
                enable_file=LEVELS["webui"]["create_file"],
                enable_color=not windows
            ),
            get_settings_callback=self.get_settings,
            update_settings_callback=self.update_settings,
            get_state_callback=self.get_state,
            connect_all_callback=self.connect_all,
            connect_obs_callback=self.connect_to_obs,
            connect_teamspeak_callback=self.connect_to_teamspeak,
            stop_all_callback=self.stop_all,
            ts_user_map_callback=self.get_ts_user_map,
            obs_scene_map_callback=self.get_obs_scene_map,
            re_init_obs_callback=self.re_init_obs,
            toggle_autoconnect_callback=self.toggle_autoconnect,
            change_webui_settings_callback=self.change_webui_settings,
            set_blinking_callback=self.set_blinking,
            set_user_mute_behavior_callback=self.set_user_mute_behavior,
            start_speaking_animation_callback=self.start_speaking_animation_callback,
            stop_speaking_animation_callback=self.stop_speaking_animation_callback,
            get_groups_callback=self.get_groups,
            set_group_callback=self.set_group,
            get_current_group_callback=self.get_current_group,
            create_new_group_callback=self.create_new_group,
            new_scene_callback=self.create_scene,
            ts_re_init_callback=self.ts_reinit,
            version=self.version,
            host=self.settings.host,
            port=self.settings.port
        )

    @async_log_wrapped
    async def change_webui_settings(self, host: str, port: int) -> None:
        self.logger.info(f"Changed webui settings to {host}:{port}")
        self.settings.host = host
        self.settings.port = port
        self.logger.debug("Updating settings")
        await self.update_settings(self.settings)
        self.logger.trace("Creating delayed restart task")
        Thread(target=self.delayed_ui_restart, name="Delayed UI restart").start()

    def delayed_ui_restart(self) -> None:
        self.web_ui.close()
        time.sleep(1)
        self.init_webui()
        self.web_ui.start()

    def connect_all(self) -> None:
        if self.stop_event.is_set():
            self.logger.debug("Resetting stop event")
            self.stop_event.clear()
            self.logger.debug("Starting auto connect")
            Thread(target=self.autoconnect, name="Auto connect loop").start()

    @async_log_wrapped
    async def connect_to_teamspeak(self) -> bool:
        self.logger.info("Connecting to TeamSpeak")
        if self.settings.teamspeak is None: return False
        if self.team_speak_6_connector.is_connected: return True
        if self.settings.teamspeak.api == "":
            auth = await self.team_speak_6_connector.request_auth(self.settings.teamspeak)
            self.settings.teamspeak.api = auth
            await self.update_settings(self.settings)
        try:
            return await self.team_speak_6_connector.connect(self.settings.teamspeak)
        except OSError:
            self.logger.info("Connecting to TeamSpeak failed")
            return False

    @async_log_wrapped
    async def connect_to_obs(self) -> bool:
        self.logger.info("Connecting to OBS")
        if self.settings.obs is None: return False
        if self.obs_connector.is_connected: return True
        try:
            return await  self.obs_connector.connect(self.settings.obs)
        except OSError:
            self.logger.info("Connecting to OBS failed")
            return False

    @async_log_wrapped
    async def re_init_obs(self) -> None:
        await self.obs_connector.re_init_obs()

    def get_state(self) -> Tuple[bool, bool]:
        return bool(self.team_speak_6_connector.is_connected), bool(self.obs_connector.is_connected)

    def start(self):
        self.logger.trace(f"Current settings: {self.settings}")
        if self.settings and self.settings.autoconnect:
            Thread(target=self.autoconnect, name="Auto connect loop").start()
        # noinspection HttpUrlsUsage
        self.logger.info(f"Serving webUI at http://{self.settings.host}:{self.settings.port}")
        self.web_ui.start()
        show_open_calls(self.logger.trace)
        while True:
            try:
                time.sleep(0.5)
            except KeyboardInterrupt:
                self.close()
                break

    def autoconnect(self) -> None:
        if not self.settings or not self.settings.autoconnect: return
        self.logger.debug("Starting auto connect loop")
        asyncio.new_event_loop().run_until_complete(self.autoconnect_loop())

    @async_log_wrapped
    async def teamspeak_disconnected(self) -> None:
        self.logger.debug("Team Speak disconnected")
        if not self.obs_connector.is_connected: return
        self.logger.trace(f"Setting all users to {UserStatus.Left}")
        await self.obs_connector.set_all_user_to(UserStatus.Left)

    @async_log_wrapped
    async def autoconnect_loop(self) -> None:
        while not self.stop_event.is_set() and self.settings and self.settings.autoconnect:
            try:
                self.logger.trace(f"Checking if Team Speak is connected {self.team_speak_6_connector.is_connected}")
                if not self.team_speak_6_connector.is_connected:
                     await self.connect_to_teamspeak()
            except TeamSpeakException as tse:
                self.logger.error("Team Speak failed to connect", tse)
            except ConnectionRefusedError:
                pass
            try:
                self.logger.trace(f"Checking if OBS is connected {self.obs_connector.is_connected}")
                if not self.obs_connector.is_connected:
                    await self.connect_to_obs()
            except OBSException as oe:
                self.logger.error("OBS failed to connect", oe)
            except ConnectionRefusedError:
                pass
            await sleep(5)
        await sleep(10)

    def get_settings(self) -> Settings:
        return self.settings

    @async_log_wrapped
    async def toggle_autoconnect(self, value: bool) -> None:
        self.logger.debug(f"Toggling auto connect to {value}")
        self.settings.autoconnect = value
        self.logger.trace("Updating settings")
        await self.update_settings(self.settings)
        if self.settings.autoconnect:
            Thread(target=self.autoconnect, name="Auto connect loop").start()

    @async_log_wrapped
    async def set_blinking(self, value: bool) -> None:
        self.logger.debug(f"Setting blinking {value}")
        settings_copy = self.settings.copy()
        settings_copy.obs.blink_enabled = value
        self.logger.trace("Updating settings")
        await self.update_settings(settings_copy)

    @async_log_wrapped
    async def set_user_mute_behavior(self, value: bool) -> None:
        self.logger.debug(f"Setting user_mute_behavior {'Left' if value else 'Muted'}")
        settings_copy = self.settings.copy()
        settings_copy.teamspeak.user_mute_behavior = value
        self.logger.trace("Updating settings")
        await self.update_settings(settings_copy)

    @async_log_wrapped
    async def start_speaking_animation_callback(self, value: bool) -> None:
        self.logger.debug(f"Setting start speaking animation {value}")
        settings_copy = self.settings.copy()
        settings_copy.speak_start_animation_enabled = value
        self.logger.trace("Updating settings")
        await self.update_settings(settings_copy)

    @async_log_wrapped
    async def stop_speaking_animation_callback(self, value: bool) -> None:
        self.logger.debug(f"Setting stop speaking animation {value}")
        settings_copy = self.settings.copy()
        settings_copy.speak_end_animation_enabled = value
        self.logger.trace("Updating settings")
        await self.update_settings(settings_copy)

    @async_log_wrapped
    async def update_settings(self, data: Settings) -> None:
        if await self.database.upsert_settings(data):
            if self.settings.is_empty():
                self.settings = data
                return
            (reconnect_teamspeak, reconnect_obs) = self.settings.which_changed(data)
            self.settings = data
            if reconnect_obs and self.obs_connector.is_connected:
                self.obs_connector.close()
                while self.obs_connector.is_connected:
                    await sleep(0.3)
                await self.connect_to_obs()
            if reconnect_teamspeak and self.team_speak_6_connector.is_connected:
                self.team_speak_6_connector.close()
                while self.team_speak_6_connector.is_connected:
                    await sleep(0.3)
                await self.connect_to_teamspeak()

    @async_log_wrapped
    async def user_state_changed(self, user: str, target_state: UserStatus) -> None:
        self.logger.debug(f"Change state requested for {user} -> {target_state}")
        if target_state.value == UserStatus.Speaking.value and self.settings.speak_start_animation_enabled and self.obs_connector.check_user_has(user, UserStatus.StartSpeaking):
            self.logger.trace("Speak start animation enabled")
            await self.obs_connector.set_user_to(user, UserStatus.StartSpeaking)
            self.logger.trace("Speak start set")
            time.sleep(.05)
        elif target_state.value == UserStatus.Quiet.value and self.settings.speak_end_animation_enabled and self.obs_connector.check_user_has(user, UserStatus.StopSpeaking):
            self.logger.trace("Speak end animation enabled")
            await self.obs_connector.set_user_to(user, UserStatus.StopSpeaking)
            self.logger.trace("Speak end set")
            time.sleep(.05)
        self.logger.trace(f"Setting state to {target_state}")
        await self.obs_connector.set_user_to(user, target_state)

    @async_log_wrapped
    async def create_new_group(self, target_user: str, group_name: str) -> None:
        self.logger.info(f"Creating new group for {target_user}")
        await self.obs_connector.request_copy(target_user=target_user, new_group_name=group_name)
        while self.obs_connector.copy_request.is_set:
            await sleep(0.3)
        self.logger.debug(f"New group {'successfully created' if self.obs_connector.copy_request.last_result else 'creation failed'}")
        if not self.obs_connector.copy_request.last_result:
            raise Exception(f"Could not create new group {group_name} for {target_user}") if self.obs_connector.copy_request.last_thrown is None else self.obs_connector.copy_request.last_thrown

    def stop_all(self) -> None:
        self.stop_event.set()
        self.logger.trace("Stop event set")
        self.obs_connector.close()
        self.logger.trace("OBS close called")
        self.team_speak_6_connector.close()
        self.logger.trace("TS6 close called")

    def close(self):
        if self.closed: return
        self.logger.trace("Close called")
        loop = asyncio.new_event_loop()
        self.stop_all()
        loop.run_until_complete(self.database.close())
        self.logger.trace("Database close called")
        self.web_ui.close()
        self.logger.trace("WebUI close called")
        self.logger.debug("Waiting for TeamSpeak to stop")
        while not self.team_speak_6_connector.stopped.is_set():
            loop.run_until_complete(sleep(1))
        self.logger.debug("Waiting for OBS to stop")
        while not self.obs_connector.stopped.is_set():
            loop.run_until_complete(sleep(1))
        self.closed = True
        self.logger.debug("All processes closed!")

    async def ts_reinit(self) -> None:
        self.team_speak_6_connector.close()
        while not self.team_speak_6_connector.stopped.is_set():
            await sleep(0.5)
        await self.connect_to_teamspeak()

    def get_ts_user_map(self) -> dict:
        if not self.team_speak_6_connector.is_connected:
            raise KnownError("TeamSpeak not connected", 503)
        user_map = self.team_speak_6_connector.get_user_map()
        for user in user_map["users"]:
            user["valid"] = self.obs_connector.user_scenes.get(user["name"], None) is not None if self.obs_connector.is_connected else None
        return user_map

    async def create_scene(self, user_name: str) -> None:
        self.logger.info(f"Creating new scene for {user_name}")
        await self.obs_connector.request_new_scene_for(user_name=user_name)
        while self.obs_connector.create_event.is_set:
            await sleep(0.3)
        self.logger.debug(f"New scene creation finished for {user_name}")
        if self.obs_connector.create_event.last_thrown is not None:
            raise Exception(f"Could not create new scene for {user_name}") from self.obs_connector.create_event.last_thrown

    def get_obs_scene_map(self) -> dict:
        if not self.obs_connector.is_connected:
            raise KnownError("OBS not connected", 503)
        return self.obs_connector.get_scene_map()

    def get_groups(self) -> List[str]:
        return self.obs_connector.get_groups()

    def get_current_group(self) -> str:
        return self.obs_connector.current_group

    def set_group(self, group: str) -> None:
        self.obs_connector.select_group = group

if __name__=="__main__":
    DATA_FOLDER = path.join(path.abspath('.'), "data")
    LOG_FOLDER = path.join(DATA_FOLDER, "logs")
    fp = open(path.join(DATA_FOLDER, "log_settings"), 'r')
    LEVELS = load(fp)
    fp.close()
    fp = open(path.join(DATA_FOLDER, 'version'), 'r')
    VERSION = fp.read()
    fp.close()
    windows = system() == "Windows"  # Windows does not always support colors.

    bridge_logger = Logger(
        log_to_console=True,
        use_caller_name=True,
        use_file_names=True,
        level=LEVEL.from_string(LEVELS["bridge"]["level"]),
        log_file_name="bridge.log",
        log_folder=LOG_FOLDER,
        level_only_valid_for_console=True,
        max_caller_chain_size=5,
        max_logfile_lifetime=2,
        enable_file=LEVELS["bridge"]["create_file"],
        enable_color=not windows
    )
    bridge_logger.info(f"Starting application version {'-'.join(VERSION.split('\n'))}")
    bridge = Bridge(bridge_logger, VERSION)
    bridge_logger.debug("Registering atexit")
    atexit.register(bridge.close)
    bridge.start()
    bridge_logger.debug("Finished")
    show_open_calls(bridge_logger.trace)
