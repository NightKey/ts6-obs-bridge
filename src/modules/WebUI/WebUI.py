from typing import Callable, Tuple, Coroutine, Any, cast, List

from smdb_logger import Logger
from smdb_web_server import Server, UrlData, Protocol, KnownError, DirectoryWalker
from json import loads, dumps
from os import path

from .. import TeamSpeakException, Settings, OBSException


class WebUI:
    server: Server
    logger: Logger
    get_settings_callback: Callable[[], Settings]
    update_settings_callback: Callable[[Settings], Coroutine[Any, Any, None]]
    toggle_autoconnect_callback: Callable[[bool], Coroutine[Any, Any, None]]
    get_state_callback: Callable[[], Tuple[bool, bool]]
    connect_all_callback: Callable[[], None]
    connect_obs_callback: Callable[[], Coroutine[Any, Any, bool]]
    connect_teamspeak_callback: Callable[[], Coroutine[Any, Any, bool]]
    stop_all_callback: Callable[[], None]
    ts_user_map_callback: Callable[[], dict]
    obs_scene_map_callback: Callable[[], dict]
    re_init_obs_callback: Callable[[], Coroutine[Any, Any, None]]
    change_webui_settings_callback: Callable[[str, int], Coroutine[Any, Any, None]]
    set_blinking_callback: Callable[[bool], Coroutine[Any, Any, None]]
    set_user_mute_behavior_callback: Callable[[bool], Coroutine[Any, Any, None]]
    start_speaking_animation_callback: Callable[[bool], Coroutine[Any, Any, None]]
    stop_speaking_animation_callback: Callable[[bool], Coroutine[Any, Any, None]]
    get_groups_callback: Callable[..., List[str]]
    get_current_group_callback: Callable[..., str]
    set_group_callback: Callable[[str], None]
    create_new_group_callback: Callable[[str, str], Coroutine[Any, Any, None]]
    ts_re_init_callback: Callable[..., Coroutine[Any, Any, None]]
    new_scene_callback: Callable[[str], Coroutine[Any, Any, None]]
    version: str


    def __init__(
            self,
            logger: Logger,
            get_settings_callback: Callable[[], Settings],
            update_settings_callback: Callable[[Settings], Coroutine[Any, Any, None]],
            get_state_callback: Callable[[], Tuple[bool, bool]],
            connect_all_callback: Callable[[], None],
            connect_obs_callback: Callable[[], Coroutine[Any, Any, bool]],
            connect_teamspeak_callback: Callable[[], Coroutine[Any, Any, bool]],
            stop_all_callback: Callable[[], None],
            ts_user_map_callback: Callable[[], dict],
            obs_scene_map_callback: Callable[[], dict],
            toggle_autoconnect_callback: Callable[[bool], Coroutine[Any, Any, None]],
            re_init_obs_callback: Callable[[], Coroutine[Any, Any, None]],
            change_webui_settings_callback: Callable[[str, int], Coroutine[Any, Any, None]],
            set_blinking_callback: Callable[[bool], Coroutine[Any, Any, None]],
            set_user_mute_behavior_callback: Callable[[bool], Coroutine[Any, Any, None]],
            start_speaking_animation_callback: Callable[[bool], Coroutine[Any, Any, None]],
            stop_speaking_animation_callback: Callable[[bool], Coroutine[Any, Any, None]],
            get_groups_callback: Callable[..., List[str]],
            set_group_callback: Callable[[str], None],
            get_current_group_callback: Callable[..., str],
            create_new_group_callback: Callable[[str, str], Coroutine[Any, Any, None]],
            ts_re_init_callback: Callable[..., Coroutine[Any, Any, None]],
            new_scene_callback: Callable[[str], Coroutine[Any, Any, None]],
            version: str,
            host: str,
            port: int
    ):
        self.logger = logger
        self.get_settings_callback = get_settings_callback
        self.update_settings_callback = update_settings_callback
        self.get_state_callback = get_state_callback
        self.connect_all_callback = connect_all_callback
        self.connect_obs_callback = connect_obs_callback
        self.connect_teamspeak_callback = connect_teamspeak_callback
        self.stop_all_callback = stop_all_callback
        self.ts_user_map_callback = ts_user_map_callback
        self.obs_scene_map_callback = obs_scene_map_callback
        self.toggle_autoconnect_callback = toggle_autoconnect_callback
        self.re_init_obs_callback = re_init_obs_callback
        self.change_webui_settings_callback = change_webui_settings_callback
        self.set_blinking_callback = set_blinking_callback
        self.set_user_mute_behavior_callback = set_user_mute_behavior_callback
        self.start_speaking_animation_callback = start_speaking_animation_callback
        self.stop_speaking_animation_callback = stop_speaking_animation_callback
        self.get_groups_callback = get_groups_callback
        self.set_group_callback = set_group_callback
        self.get_current_group_callback = get_current_group_callback
        self.create_new_group_callback = create_new_group_callback
        self.ts_re_init_callback = ts_re_init_callback
        self.new_scene_callback = new_scene_callback
        self.server = Server(host=host, port=port, root_path=path.dirname(__file__), logger=logger, title="Stream Control Panel", forward_exception_message=True)
        self.version = version
        # Main page
        self.server.add_url_rule("/", self.index)
        self.server.add_url_rule("/update_settings", self.update_settings)
        self.server.add_url_rule("/toggle_autoconnect", self.toggle_autoconnect)
        self.server.add_url_rule("/set_blinking", self.set_blinking)
        self.server.add_url_rule("/set_user_mute_behavior", self.set_user_mute_behavior)
        self.server.add_url_rule("/start_speaking_animation", self.start_speaking_animation)
        self.server.add_url_rule("/stop_speaking_animation", self.stop_speaking_animation)
        self.server.add_url_rule("/settings", self.get_settings, disable_cache=True)
        self.server.add_url_rule("/state", self.get_state, disable_cache=True)
        self.server.add_url_rule("/connect_all", self.connect_all)
        self.server.add_url_rule("/connect_obs", self.connect_obs)
        self.server.add_url_rule("/connect_teamspeak", self.connect_teamspeak)
        self.server.add_url_rule("/stop_all", self.stop_all)
        # TeamSpeak
        self.server.add_url_rule("/teamspeak", self.teamspeak)
        self.server.add_url_rule("/teamspeak_user_map", self.ts_user_map, disable_cache=True)
        self.server.add_url_rule("/teamspeak_re_init", self.ts_re_init)
        self.server.add_url_rule("/new_scene", self.new_scene)
        # OBS
        self.server.add_url_rule("/obs", self.obs)
        self.server.add_url_rule("/current_group", self.get_current_group, disable_cache=True)
        self.server.add_url_rule("/groups", self.get_groups, disable_cache=True)
        self.server.add_url_rule("/group", self.set_group)
        self.server.add_url_rule("/obs_scenes", self.obs_scene_map, disable_cache=True)
        self.server.add_url_rule("/reinit_obs", self.re_init_obs)
        self.server.add_url_rule("/create_group", self.create_new_group)
        # WebUI
        self.server.add_url_rule("/webui", self.webui)
        self.server.add_url_rule("/change_webui", self.save_webui)


    def start(self) -> None:
        base_path = path.dirname(path.abspath(__file__))
        walker = DirectoryWalker(base_path)
        self.server.serve_forever_threaded(templates=walker.load_path(path.join(base_path, "templates")), static=walker.load_path(path.join(base_path, "static")))

    def index(self, _) -> str:
        return self.server.render_template_file(name="index.html", page_title=f"Stream Control Panel v{self.version}")

    def teamspeak(self, _) -> str:
        return cast(str, self.server.render_static_file("teamspeak"))

    def obs(self, _) -> str:
        return cast(str, self.server.render_static_file("obs"))

    def webui(self, _) -> str:
        return cast(str, self.server.render_static_file("webui"))

    def ts_user_map(self, _) -> str:
        return dumps(self.ts_user_map_callback())

    @Protocol.Post
    async def ts_re_init(self, _) -> None:
        await self.ts_re_init_callback()

    def obs_scene_map(self, _) -> str:
        return dumps(self.obs_scene_map_callback())

    @Protocol.Post
    async def set_blinking(self, url_data: UrlData) -> None:
        await self.set_blinking_callback(loads(url_data.data.decode())['value'])

    @Protocol.Post
    async def set_user_mute_behavior(self, url_data: UrlData) -> None:
        await self.set_user_mute_behavior_callback(loads(url_data.data.decode())['value'])

    @Protocol.Post
    async def update_settings(self, url_data: UrlData) -> None:
        await self.update_settings_callback(Settings.from_json(loads(url_data.data.decode())))

    @Protocol.Post
    async def toggle_autoconnect(self, url_data: UrlData) -> None:
        await self.toggle_autoconnect_callback(loads(url_data.data.decode())["value"])

    @Protocol.Post
    async def start_speaking_animation(self, url_data: UrlData) -> None:
        await self.start_speaking_animation_callback(loads(url_data.data.decode())["value"])

    @Protocol.Post
    async def stop_speaking_animation(self, url_data: UrlData) -> None:
        await self.stop_speaking_animation_callback(loads(url_data.data.decode())["value"])

    async def get_groups(self, _: UrlData) -> str:
        return dumps(self.get_groups_callback())

    @Protocol.Post
    async def set_group(self, url_data: UrlData) -> str:
        self.set_group_callback(loads(url_data.data.decode())["value"])
        return "{}"

    async def get_current_group(self, _: UrlData) -> str:
        return dumps({ "group": self.get_current_group_callback() })

    def get_settings(self, _: UrlData) -> str:
        settings = self.get_settings_callback()
        return dumps(settings.to_json())

    def get_state(self, _: UrlData) -> str:
        states = self.get_state_callback()
        return dumps({"teamspeak_connected":states[0], "OBS_connected":states[1]})

    @Protocol.Post
    def connect_all(self, _: UrlData) -> None:
        self.connect_all_callback()

    @Protocol.Post
    async def connect_obs(self, _: UrlData) -> str:
        try:
            return dumps({"connected":await self.connect_obs_callback()})
        except OBSException as ex:
            raise KnownError(reason=ex.message, response_code=500)

    @Protocol.Post
    async def connect_teamspeak(self, _: UrlData) -> str:
        try:
            return dumps({"connected":await self.connect_teamspeak_callback()})
        except TeamSpeakException as ex:
            raise KnownError(reason=ex.message, response_code=500)

    @Protocol.Post
    async def stop_all(self, _: UrlData) -> None:
        self.stop_all_callback()

    @Protocol.Post
    async def re_init_obs(self, _: UrlData) -> None:
        await self.re_init_obs_callback()

    @Protocol.Post
    async def create_new_group(self, url_data: UrlData) -> None:
        data = loads(url_data.data.decode())
        await self.create_new_group_callback(data["target_user"], data["group"])

    @Protocol.Post
    async def save_webui(self, url_data: UrlData) -> None:
        data = loads(url_data.data.decode())
        await self.change_webui_settings_callback(data["host"], data["port"])

    @Protocol.Post
    async def new_scene(self, url_data: UrlData) -> None:
        name = loads(url_data.data.decode())["value"]
        await self.new_scene_callback(name)

    def close(self):
        self.server.stop()
