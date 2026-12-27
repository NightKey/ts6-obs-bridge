import asyncio
from asyncio import timeout, Queue, create_task, Event, Task, Lock, sleep
import base64
import hashlib
from typing import Dict, List, Any, Tuple

from smdb_logger import Logger
from websockets import connect, ClientConnection, ConnectionClosedOK, ConnectionClosedError, State, CloseCode
from json import loads, dumps
from time import time
import random

from . import OpCode, SceneItem, Request, RequestType, OBSException, CopyEvent, CreateEvent
from .. import UserStatus, BaseConnector, async_wrapped, OBSSettings


# Documentation: https://github.com/obsproject/obs-websocket/blob/master/docs/generated/protocol.md

class OBSConnector(BaseConnector):
    __logger: Logger
    sync_lock = Lock()
    user_scenes: Dict[str, SceneItem] = {}
    requested_states: Dict[str, UserStatus] = {}
    current_state: Dict[str, UserStatus] = {}
    current_groups: Dict[str, str] = {}
    current_group: str = "default"
    select_group: str = "default"
    message_queue: Queue
    blink_enabled: bool
    low_blinking_interval: int
    high_blinking_interval: int
    blink_time: int
    watchdog_loop_task: Task | None = None
    websocket: ClientConnection | None = None
    blinking_tasks: Dict[str, Task] = {}
    obs_initialized_event: Event = Event()
    stop_event: Event = Event()
    stopped: Event = Event()
    failed: bool = False
    copy_request: CopyEvent = CopyEvent()
    create_event: CreateEvent = CreateEvent()
    scene_item_name_list = [f"$USERNAME-muted", f"$USERNAME-quiet", f"$USERNAME-speaking", f"$USERNAME-quiet-blinking", f"$USERNAME-speaking-blinking", f"$USERNAME-startSpeaking", f"$USERNAME-stopSpeaking"]

    @property
    def request_id(self) -> str:
        return f"ts6-obs-bridge-{int(time())}-{random.randint(100,999)}"

    @property
    def is_connected(self) -> bool:
        return self.websocket is not None and self.websocket.state == State.OPEN

    @property
    def logger(self) -> Logger:
        return self.__logger

    @property
    def name(self) -> str:
        return "OBSConnector"

    def __init__(self, logger: Logger):
        self.__logger = logger
        self.stopped.set()

    async def send(self, data: dict, op_code: OpCode):
        self.logger.debug(f"Sending opcode: {op_code.name}")
        self.logger.trace(f"Data: {data}")
        await self.websocket.send(
            dumps(
                {
                    "op": op_code.value,
                    "d": data
                }
            )
        )

    @async_wrapped
    async def watchdog_loop(self):
        self.logger.trace("Starting watchdog loop")
        while not self.stop_event.is_set():
            self.logger.heartbeat(".")
            if not self.obs_initialized_event.is_set() and not self.stopped.is_set():
                await self.__re_init_obs()
            if self.select_group != self.current_group:
                if not await self.set_group(self.select_group):
                    self.select_group = self.current_group
            if self.copy_request.is_set:
                try:
                    result = await self.create_copy()
                    self.copy_request.clear(result)
                except Exception as ex:
                    self.copy_request.fail(ex)
            if self.create_event.is_set:
                try:
                    await self.create_new_scene()
                    self.create_event.clear()
                except Exception as ex:
                    self.create_event.fail(ex)
            await asyncio.sleep(0.5)
        await self.snapshot_current_state()
        if not self.failed: await self.set_all_user_to(UserStatus.Left)
        await self.__cleanup()

    @async_wrapped
    async def retrieve_loop(self):
        self.logger.debug("Starting retrieve loop")
        while not self.stopped.is_set() and self.websocket is not None:
            try:
                async with timeout(0.5):
                    message = await self.websocket.recv()
                    await self.message_queue.put(message)
                self.logger.heartbeat(".")
            except TimeoutError:
                continue
            except ConnectionClosedOK as cco:
                if cco.rcvd is not None and cco.rcvd.code == CloseCode.NORMAL_CLOSURE: break
                self.logger.warning(f"OBS Closed the connection without error. Reason: {cco.rcvd.reason if cco.rcvd else 'not given'}")
                self.failed = True
                self.stop_event.set()
                self.stopped.set()
            except ConnectionClosedError as cce:
                self.logger.error("OBS Closed connection with error", cce)
                self.failed = True
                self.stop_event.set()
                self.stopped.set()
        self.logger.debug(f"Watchdog exiting because {'stopped is set' if self.stopped.is_set() else 'no idea'}")

    @async_wrapped
    async def get_message(self, required_op_code: OpCode) -> dict:
        try:
            message = await self.message_queue.get()
            if not message:
                raise OBSException("Empty response retrieved, incorrect password")
            response = loads(message)
            if response['op'] != required_op_code.value:
                raise OBSException(f"Response identifier {response['op']} is not valid {required_op_code.value}")
            return response
        except OBSException as ex:
            await self.websocket.close()
            self.websocket = None
            raise ex

    @async_wrapped
    async def connect(self, settings: OBSSettings) -> bool:
        self.stop_event.clear()
        self.stopped.clear()
        self.message_queue = Queue()
        self.logger.info(f"Connecting to OBS on ws://{settings.ip}:{settings.port}")
        self.websocket = await connect(f"ws://{settings.ip}:{settings.port}/websockets")
        create_task(self.retrieve_loop(), name="OBS retrieve task")
        # Adapted from Elektordi(https://github.com/Elektordi/obs-websocket-py/blob/master/obswebsocket/core.py) , MIT License
        response = await self.get_message(OpCode.Hello)
        auth = ""
        if 'authentication' in response['d']:
            secret = base64.b64encode(
                hashlib.sha256(
                    (settings.password + response['d']['authentication']['salt']).encode('utf-8')
                ).digest()
            )
            auth = base64.b64encode(
                hashlib.sha256(
                    secret + response['d']['authentication']['challenge'].encode('utf-8')
                ).digest()
            ).decode('utf-8')
        else:
            self.logger.warning("Password authentication is recommended, but not present!")

        self.logger.debug("Sending identify request")
        await self.send(
            {
                "rpcVersion": 1,
                "authentication": auth,
                "eventSubscriptions": 0
            },
            OpCode.Identify
        )

        response = await self.get_message(OpCode.Identified)
        self.logger.trace(f"Identify response: {response}")
        if response['d'].get('negotiatedRpcVersion') != 1:
            if self.websocket is not None: #It cannot be None here, but the IDE can't know that
                await self.websocket.close()
                self.websocket = None
            raise OBSException("Bad RpcVersion")

        self.logger.debug(f"OBS Connected. Requested states: {[user + '-' + state.name for user, state in self.requested_states.items()]}")
        self.blink_enabled = settings.blink_enabled
        self.low_blinking_interval = settings.low_blink_interval
        self.high_blinking_interval = settings.high_blink_interval
        self.blink_time = settings.blink_time
        await self.init_obs()
        self.failed = False
        self.watchdog_loop_task = create_task(self.watchdog_loop(), name="OBS watchdog task")
        return True

    def close(self) -> None:
        if self.stop_event.is_set(): return
        self.logger.info("Closing OBS connector")
        self.stop_event.set()
        if self.watchdog_loop_task is None:
            self.stopped.set()

    def check_user_has(self, user: str, status: UserStatus) -> bool:
        return status in self.user_scenes[user].current_subitems.keys()

    @async_wrapped
    async def __cleanup(self) -> None:
        self.logger.info("Cleanup")
        for task in self.blinking_tasks.values():
            task.cancel()
        if self.websocket is not None: #Same here, should not be None, but IDE can't know that
            await self.websocket.close()
            self.websocket = None
        self.user_scenes.clear()
        self.watchdog_loop_task = None
        self.stopped.set()

    @async_wrapped
    async def snapshot_current_state(self) -> None:
        self.logger.debug("Snapshotting current state")
        for user, data in self.user_scenes.items():
            state = UserStatus.Left
            for key, item in data.current_subitems.items():
                if item.enabled:
                    state = key
                    break
            if state == UserStatus.Left: continue
            group = data.current_group_name
            self.logger.debug(f"{user}: [{group}] {state}")
            self.requested_states[user] = state
            self.current_groups[user] = group

    @async_wrapped
    async def re_init_obs(self) -> None:
        self.obs_initialized_event.clear()
        while not self.obs_initialized_event.is_set():
            await asyncio.sleep(0.1)

    @async_wrapped
    async def __re_init_obs(self) -> None:
        self.user_scenes.clear()
        self.current_groups.clear()
        self.select_group = "default"
        await self.init_obs()

    @async_wrapped
    async def init_obs(self) -> None:
        self.logger.info("Initializing OBS")
        scene_request = Request(RequestType.GetSceneList, self.request_id).to_request_dict()
        self.logger.debug("Getting all available scenes")
        await self.send(scene_request, OpCode.Request)
        scene_request_response = await self.get_message(required_op_code=OpCode.RequestResponse)
        self.logger.trace(f"Scene bulk request response: {scene_request_response}")
        if not scene_request_response['d']["requestStatus"]["result"]:
            self.logger.warning("Failed to get scene list.")
            await self.__cleanup()
            raise OBSException("Failed to get scene list.")
        for scene in scene_request_response['d']["responseData"]['scenes']:
            name = scene["sceneName"]
            if "ts6-obs-" in name:
                scene_user = name.split('ts6-obs-')[-1]
                item = SceneItem(itemName=name, actual_name=name, itemId=scene["sceneIndex"], enabled=scene_user in self.requested_states)
                self.user_scenes[scene_user] = item
                await self.fill_and_set_sub_items(item, scene_user)
                if item.enabled:
                    del self.requested_states[scene_user]
                    self.add_blinking_to_user(scene_user, item)
        self.obs_initialized_event.set()

    def add_blinking_to_user(self, scene_user: str, scene: SceneItem):
        if scene.has_blinking and self.blink_enabled:
            self.logger.debug(f"Adding blinking to user {scene_user}")
            self.blinking_tasks[scene_user] = create_task(self.blinking_task(scene_user), name=f"{scene_user} blinking task")

    @async_wrapped
    async def fill_and_set_sub_items(self, scene: SceneItem, scene_user: str) -> None:
        self.logger.debug(f"Setting {scene} to a known, all off state if no request was for that name")
        request = Request(
            requestType=RequestType.GetSceneItemList,
            requestId=self.request_id,
            requestData={"sceneName": scene.itemName}
        ).to_request_dict()
        await self.send(request, OpCode.Request)
        response = await self.get_message(required_op_code=OpCode.RequestResponse)
        if not response['d']["requestStatus"]["result"]:
            self.logger.error(f"Failed to get item list for scene {scene.itemName}.")
            return
        requests = self.parse_scene_data(scene, scene_user, response['d']["responseData"]["sceneItems"])

        if len(requests) == 0: return
        batch_request = {
            "requestId": self.request_id,
            "executionType": 2,
            "requests": requests
        }
        await self.send(batch_request, OpCode.RequestBatch)
        await self.get_message(OpCode.RequestBatchResponse)

    def parse_scene_data(self, scene: SceneItem, scene_user: str, data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        self.logger.debug(f"Preparing data for {scene_user}")
        requests = []
        temp_statuses: Dict[str, Dict[UserStatus, SceneItem]] = {}
        for item in data:
            subitem_name = item["sourceName"].split('-')[-1]
            if '-:' in item["sourceName"] and ':-' in item["sourceName"]:
                group_name = item["sourceName"].split('-:')[-1].split(':-')[0]
            else:
                group_name = "default"
            sub_item = SceneItem(
                itemName=subitem_name,
                actual_name=item["sourceName"],
                itemId=item["sceneItemId"],
                enabled=scene_user in self.requested_states and subitem_name == self.requested_states[
                    scene_user].value and group_name == self.current_group
            )
            self.logger.trace(
                f"Scene request created for {scene.itemName}-{subitem_name}. IsEnabled: {sub_item.enabled}")
            requests.append(sub_item.get_request(scene.itemName, self.request_id).to_request_dict())
            try:
                status = UserStatus.from_string(subitem_name)
            except NotImplementedError:
                continue
            if status == UserStatus.Blinking:
                parent_string = item["sourceName"].split('-')[-2]
                try:
                    parent_status = UserStatus.from_string(parent_string)
                    if group_name not in temp_statuses:
                        temp_statuses[group_name] = {}
                    if parent_status not in scene.sub_items.keys():
                        temp_statuses[group_name][parent_status] = sub_item
                    else:
                        scene.sub_items[group_name][parent_status].add_sub_item(status, sub_item)
                        self.logger.debug(
                            f"Scene subitem added to \"{scene.sub_items[group_name][parent_status].itemName}\": {sub_item.itemName} Group: {group_name}")
                    continue
                except NotImplementedError:
                    self.logger.error(
                        f"Scene name was incorrect: {item['sourceName']}. `{parent_string}` is not a valid state.")
                    continue
            scene.add_sub_item(key=status, sub_item=sub_item, group_name=group_name)
            self.logger.debug(f"Scene subitem added to {scene.itemName}: {sub_item.itemName} Group: {group_name}")
        for group_name, items in temp_statuses.items():
            for key, value in items.items():
                scene.sub_items[group_name][key].add_sub_item(UserStatus(value.itemName), value)
                self.logger.debug(
                    f"Scene subitem added to {scene.sub_items[group_name][key].itemName}: {value.itemName} Group: {group_name}"
                )
        return requests

    @async_wrapped
    async def set_all_user_to(self, target_state: UserStatus, only_present: bool = False) -> None:
        self.logger.debug(f"Setting all {len(self.user_scenes.keys())} user to {target_state}")
        for name in self.user_scenes.keys():
            await self.set_user_to(name, target_state, only_present)

    @async_wrapped
    async def blinking_task(self, user: str) -> None:
        self.logger.debug(f"Creating blinking task for {user}")
        while not self.stop_event.is_set():
            sleep_between_blinks = random.randint(self.low_blinking_interval, self.high_blinking_interval) / 1000
            self.logger.debug(f"Sleeping for {sleep_between_blinks} seconds")
            await sleep(sleep_between_blinks)
            self.logger.trace(f"Blinking task sleep finished")
            user_scene = self.user_scenes.get(user, None)
            if user_scene is None or not user_scene.enabled:
                self.logger.trace(f"User scene {user} was disabled")
                continue
            current_scene = [subitem for subitem in user_scene.current_subitems.values() if subitem.enabled][0]
            if UserStatus.Blinking not in current_scene.current_subitems.keys():
                self.logger.trace(f"User scene {user} with active scene {current_scene.itemName} has no blinking")
                continue
            await self.set_user_to(user, UserStatus(current_scene.itemName), sub_target_state=UserStatus.Blinking)
            await sleep(self.blink_time / 1000)
            if len([subitem for subitem in user_scene.current_subitems.values() if subitem.enabled]) > 0:
                self.logger.trace(f"No blinking subitems active")
                continue
            await self.set_user_to(user, UserStatus(current_scene.itemName))

    @async_wrapped
    async def set_user_to(self, name: str, target_state: UserStatus, only_present: bool = False, sub_target_state: UserStatus | None = None) -> None:
        if not self.is_connected:
            if target_state == UserStatus.Left:
                if name in self.requested_states.keys():
                    del self.requested_states[name]
                return
            self.requested_states[name] = target_state
            return
        requests = []
        self.logger.debug(f"Setting {name} user's scene to {target_state.name} with substate {sub_target_state}")
        self.current_state[name] = target_state
        scene = self.user_scenes.get(name, None)
        if scene is None or (not scene.enabled and only_present): return
        if target_state != UserStatus.Left and not scene.enabled:
            self.add_blinking_to_user(name, scene)
        elif scene.enabled and target_state == UserStatus.Left and name in self.blinking_tasks.keys():
            self.blinking_tasks[name].cancel()
            del self.blinking_tasks[name]
        scene.enabled = target_state.value != UserStatus.Left.value

        for state, scene_item in scene.current_subitems.items():
            scene_item_state = state == target_state and sub_target_state is None
            if scene_item.enabled and scene_item_state: return # Same state True, already set to that.
            if scene_item.enabled != scene_item_state:
                scene_item.enabled = scene_item_state
                requests.append(scene_item.get_request(scene.itemName, self.request_id).to_request_dict())
            # Main target handled
            for sub_state, sub_scene_item in scene_item.current_subitems.items():
                sub_scene_item_state = sub_state == sub_target_state and state == target_state
                if sub_scene_item.enabled and sub_scene_item_state: return # Same substate True, already set to that.
                sub_scene_item.enabled = sub_scene_item_state
                requests.append(sub_scene_item.get_request(scene.itemName, self.request_id).to_request_dict())

        batch_request = {
            "requestId": self.request_id,
            "executionType": 2,
            "requests": requests
        }
        await self.send(batch_request, OpCode.RequestBatch)
        await self.get_message(OpCode.RequestBatchResponse)

    async def request_copy(self, target_user: str, new_group_name: str) -> None:
        """
        Creates a request for copying the default scene items for a user with a new group name
        :param target_user: Targeted user's name
        :param new_group_name: New group name to be used
        """
        while self.copy_request.is_set:
            await sleep(0.1)
        self.copy_request.set(target_user, new_group_name)

    @async_wrapped
    async def create_copy(self) -> bool:
        """
        Creates a copy using `copy_request`'s data
        :return: If copy was created successfully
        """
        self.logger.info(f"Creating copy of user scenes for {self.copy_request.target_user}")
        target_scene = self.user_scenes.get(self.copy_request.target_user, None)
        if target_scene is None:
            self.logger.debug(f"User {self.copy_request.target_user} not found")
            return False

        selected_user_scene_items = target_scene.sub_items["default"]
        old_name_to_id_and_new_name_map = await self.duplicate_scene_items(selected_user_scene_items=selected_user_scene_items, scene_name=target_scene.actual_name)
        self.logger.debug("New scene items created")

        try:
            await self.apply_old_transformations(selected_user_scene_items=selected_user_scene_items, old_name_to_id_and_new_name_map=old_name_to_id_and_new_name_map, scene_name=target_scene.actual_name)
            self.logger.debug("Transformations applied")
        except Exception as e:
            await self.delete_scenes([_id for _id, _ in old_name_to_id_and_new_name_map.values()], target_scene.actual_name)
            raise e

        new_items = []
        for old_name, (_id, new_name) in old_name_to_id_and_new_name_map.items():
            new_items.append(
                {
                    "sourceName": new_name,
                    "sceneItemId": _id,
                }
            )
        self.parse_scene_data(scene_user=self.copy_request.target_user, scene=target_scene, data=new_items)
        return True

    @async_wrapped
    async def delete_scenes(self, scene_item_ids: List[int], scene_name: str, exception: Exception | None = None) -> None:
        """
        :param scene_item_ids: List of scene item ids to be deleted
        :param scene_name: Name pf scene the ids are contained in
        :param exception:
        :return:
        """
        self.logger.warning("Deleting scene items")
        requests = [Request(
            requestType=RequestType.RemoveSceneItem,
            requestId=self.request_id,
            requestData={
                "sceneName": scene_name,
                "sceneItemId": scene_item_id
            }
        ).to_request_dict() for scene_item_id in scene_item_ids]
        batch_request = {
            "requestId": self.request_id,
            "executionType": 2,
            "requests": requests
        }
        await self.send(batch_request, OpCode.RequestBatch)
        delete_result = await self.get_message(OpCode.RequestBatchResponse)
        delete_result_evaluation = self.evaluate_batch_result(delete_result)
        if len(delete_result_evaluation) > 0:
            new_exception = OBSException(f"Delete scenes failed: {list(delete_result_evaluation.values())[0]}")
            raise new_exception from exception if exception is not None else new_exception

    async def request_new_scene_for(self, user_name: str) -> None:
        """
        Creates a request for a new scene creation for a user.
        :param user_name: The target user's name
        """
        while self.create_event.is_set:
            await sleep(0.1)
        self.create_event.set(user_name)

    async def create_new_scene(self) -> None:
        """
        Creates a new scene with for the user and saves it.
        """
        new_scene_name = f"ts6-obs-{self.create_event.target_user}"
        self.logger.info(f"Creating new scene {new_scene_name} for user {self.create_event.target_user}")
        new_scene_request = Request(
            requestType=RequestType.CreateScene,
            requestId=self.request_id,
            requestData={"sceneName": new_scene_name}
        ).to_request_dict()
        await self.send(new_scene_request, OpCode.Request)
        new_scene_request_response = await self.get_message(OpCode.RequestResponse)
        self.logger.debug(f"Scene response: {new_scene_request_response}")
        if not new_scene_request_response["d"]["requestStatus"]["result"]:
            self.logger.warning(new_scene_request_response["d"]["requestStatus"]["comment"])
            raise OBSException("Failed to create new scene")

        self.logger.trace("Getting scene id for scene")
        scene_request = Request(RequestType.GetSceneList, self.request_id).to_request_dict()
        self.logger.debug("Getting all available scenes")
        await self.send(scene_request, OpCode.Request)
        scene_request_response = await self.get_message(required_op_code=OpCode.RequestResponse)
        self.logger.trace(f"Scene bulk request response: {scene_request_response}")
        if not scene_request_response['d']["requestStatus"]["result"]:
            raise OBSException("Failed to get scene list.")

        new_scene_item: SceneItem | None = None
        for item in scene_request_response['d']["responseData"]['scenes']:
            if item["sceneName"] != new_scene_name:
                continue
            new_scene_item = SceneItem(itemName=item["sceneName"], actual_name=item["sceneName"], itemId=item["sceneIndex"], enabled=True)
            break

        if new_scene_item is None:
            self.logger.warning(f"Failed to get scene item {new_scene_name}. Re-init OBS to see the results.")

        create_input_requests_id_name_map = {}
        create_input_requests = []
        for default_name in self.scene_item_name_list:
            temp_request_id = self.request_id
            temp_name = default_name.replace("$USERNAME", self.create_event.target_user)
            request = Request(
                requestType=RequestType.CreateInput,
                requestId=temp_request_id,
                requestData={
                    "sceneName": new_scene_name,
                    "inputName": temp_name,
                    "inputKind": "image_source"
                }
            ).to_request_dict()
            create_input_requests_id_name_map[temp_request_id] = temp_name
            create_input_requests.append(request)
        self.logger.debug("Created create input requests")

        create_input_batch_request = {
            "requestId": self.request_id,
            "executionType": 2,
            "requests": create_input_requests
        }

        await self.send(create_input_batch_request, OpCode.RequestBatch)
        create_input_response = await self.get_message(OpCode.RequestBatchResponse)
        create_input_response_evaluation = self.evaluate_batch_result(create_input_response)
        if len(create_input_response_evaluation) > 0:
            self.logger.warning(f"Failed to create input batch: {list(create_input_response_evaluation.values())[0]}")
            raise OBSException(f"Create input failed")
        self.logger.info(f"New scene with default items created for user {self.create_event.target_user}")

        reformed_data = []
        for response in create_input_response["d"]["results"]:
            name = create_input_requests_id_name_map[response["requestId"]]
            _id = response["responseData"]["sceneItemId"]
            reformed_data.append({
                "sourceName": name,
                "sceneItemId": _id
            })

        if new_scene_item is not None:
            self.user_scenes[self.create_event.target_user] = new_scene_item
            requests = self.parse_scene_data(new_scene_item, self.create_event.target_user, reformed_data)

            if len(requests) == 0: return
            batch_request = {
                "requestId": self.request_id,
                "executionType": 2,
                "requests": requests
            }
            await self.send(batch_request, OpCode.RequestBatch)
            await self.get_message(OpCode.RequestBatchResponse)

    async def duplicate_scene_items(self, scene_name: str, selected_user_scene_items: dict[UserStatus, SceneItem]) -> Dict[str, Tuple[int, str]]:
        """
        :param scene_name: Name of the scene (contains the user's name)
        :param selected_user_scene_items: User scene items
        :return: Old name to (new Id, new Name) map
        """
        get_input_settings_requests, get_input_settings_request_id_to_name_map = self.prepare_get_input_strings_request(selected_user_scene_items)
        self.logger.debug("Get input settings requests prepared")
        self.logger.trace(f"Get input settings requests: {get_input_settings_requests}")

        self.logger.trace(f"Get input settings requests id map: {get_input_settings_request_id_to_name_map}")
        get_input_settings_batch_request = {
            "requestId": self.request_id,
            "executionType": 2,
            "requests": get_input_settings_requests
        }

        await self.send(get_input_settings_batch_request, OpCode.RequestBatch)
        get_input_settings_response = await self.get_message(OpCode.RequestBatchResponse)
        get_input_settings_response_evaluation = self.evaluate_batch_result(get_input_settings_response)
        if len(get_input_settings_response_evaluation) > 0:
            raise OBSException(f"Get input settings failed: {list(get_input_settings_response_evaluation.values())[0]}")

        create_input_requests = []
        create_input_id_name_map = {}
        for result in get_input_settings_response['d']['results']:
            request_id = result['requestId']
            old_name = get_input_settings_request_id_to_name_map[request_id]
            new_name = old_name.split("-")[0] + "-:" + self.copy_request.new_group + ":-" + "-".join(
                old_name.split("-")[1:])
            input_type = result['responseData']['inputKind']
            input_settings = result['responseData']['inputSettings']
            new_request_id = self.request_id
            create_input_requests.append(
                Request(
                    requestType=RequestType.CreateInput,
                    requestId=new_request_id,
                    requestData={
                        "sceneName": scene_name,
                        "inputName": new_name,
                        "inputKind": input_type,
                        "inputSettings": input_settings
                    }
                ).to_request_dict()
            )
            create_input_id_name_map[new_request_id] = (new_name, old_name)
        self.logger.debug("Create input requests prepared")
        self.logger.trace(f"Create input requests: {create_input_requests}")

        create_input_batch_request = {
            "requestId": self.request_id,
            "executionType": 2,
            "requests": create_input_requests
        }
        await self.send(create_input_batch_request, OpCode.RequestBatch)
        create_input_response = await self.get_message(OpCode.RequestBatchResponse)
        create_input_response_evaluation = self.evaluate_batch_result(create_input_response)
        if len(create_input_response_evaluation) > 0:
            raise OBSException(f"Create input failed: {list(create_input_response_evaluation.values())[0]}")

        result = {}
        for data in create_input_response["d"]["results"]:
            new_name, old_name = create_input_id_name_map[data["requestId"]]
            result[old_name] = (data["responseData"]["sceneItemId"], new_name)
        return result

    def prepare_get_input_strings_request(self, scene_item_container: Dict[UserStatus, SceneItem]) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
        """
        Prepares the getInputStrings request
        :param scene_item_container: The scene items to use
        :return: (List of request data, Request Id to name map)
        """
        self.logger.info("Preparing get input settings requests")
        result = []
        id_name_map = {}
        for scene in scene_item_container.values():
            if len(scene.sub_items) > 0:
                _result, _id_name_map = self.prepare_get_input_strings_request(scene.sub_items["default"])
                result.extend(_result)
                id_name_map.update(_id_name_map)
            request_id = self.request_id
            result.append(
                Request(
                    requestType=RequestType.GetInputSettings,
                    requestId=request_id,
                    requestData={
                        "inputName": scene.actual_name,
                    }
                ).to_request_dict()
            )
            id_name_map[request_id] = scene.actual_name
        return result, id_name_map

    async def apply_old_transformations(self, selected_user_scene_items: dict[UserStatus, SceneItem], old_name_to_id_and_new_name_map: Dict[str, Tuple[int, str]], scene_name: str) -> None:
        """
        Copies the original transformations to the new items
        :param selected_user_scene_items: Scene items to use as base
        :param old_name_to_id_and_new_name_map: Mapping for the original name to (new id, new name)
        :param scene_name: The scene name (contains username)
        """
        get_scene_transformation_requests, get_scene_transformation_request_id_to_name_map = self.prepare_get_scene_transformation_request(selected_user_scene_items, scene_name)
        self.logger.debug("Get scene transformation requests prepared")
        self.logger.trace(f"Get scene transformation requests: {get_scene_transformation_requests}")

        get_scene_transformation_request_batch = {
            "requestId": self.request_id,
            "executionType": 2,
            "requests": get_scene_transformation_requests
        }
        await self.send(get_scene_transformation_request_batch, OpCode.RequestBatch)
        get_scene_transformation_response = await self.get_message(OpCode.RequestBatchResponse)
        get_scene_transformation_response_evaluation = self.evaluate_batch_result(get_scene_transformation_response)
        if len(get_scene_transformation_response_evaluation) > 0:
            raise OBSException(
                f"Get scene transformation failed: {list(get_scene_transformation_response_evaluation.values())[0]}")

        self.logger.debug("Preparing Set scene item transform requests")
        set_scene_transformation_requests = []
        for item in get_scene_transformation_response["d"]["results"]:
            request_name = get_scene_transformation_request_id_to_name_map[item["requestId"]]
            scene_item_id, scene_item_name = old_name_to_id_and_new_name_map[request_name]
            set_scene_transformation_requests.append(
                Request(
                    requestId=self.request_id,
                    requestType=RequestType.SetSceneItemTransform,
                    requestData={
                        "sceneName": scene_name,
                        "sceneItemId": scene_item_id,
                        "sceneItemTransform": item["responseData"]["sceneItemTransform"]
                    }
                ).to_request_dict()
            )

        set_scene_transformation_request_batch = {
            "requestId": self.request_id,
            "executionType": 2,
            "requests": set_scene_transformation_requests
        }
        await self.send(set_scene_transformation_request_batch, OpCode.RequestBatch)
        set_scene_transformation_response = await self.get_message(OpCode.RequestBatchResponse)
        set_scene_transformation_response_evaluation = self.evaluate_batch_result(set_scene_transformation_response)
        # https://github.com/obsproject/obs-websocket/pull/1367 - as long as this is not merged, this feature will not work properly
        if len(set_scene_transformation_response_evaluation) > 0:
            raise OBSException(f"Failed applying scene item transformation requests: {list(set_scene_transformation_response_evaluation.values())[0]}")

    def prepare_get_scene_transformation_request(self, scene_item_container: Dict[UserStatus, SceneItem], scene_name: str) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
        """
        Prepares the getSceneTransform request
        :param scene_item_container: The scene items to use
        :param scene_name: The scene name (contains username)
        :return: (List of request data, Request ID to name map)
        """
        self.logger.info("Preparing get scene transformation requests")
        result = []
        id_name_map = {}
        for scene in scene_item_container.values():
            if len(scene.sub_items) > 0:
                _result, _id_name_map = self.prepare_get_scene_transformation_request(scene.sub_items["default"], scene_name)
                result.extend(_result)
                id_name_map.update(_id_name_map)
            request_id = self.request_id
            result.append(
                Request(
                    requestType=RequestType.GetSceneItemTransform,
                    requestId=request_id,
                    requestData={
                        "sceneName": scene_name,
                        "sceneItemId": scene.itemId
                    }
                ).to_request_dict()
            )
            id_name_map[request_id] = scene.actual_name
        return result, id_name_map

    async def set_group(self, name: str) -> bool:
        """
        Sets the currently used group for the OBS connection
        :param name: Name of the group to set
        :return: Returns true if at least one user has the group enabled
        """
        self.logger.debug(f"Setting {name} group")
        success = False
        for user, scene in self.user_scenes.items():
            if name in scene.group_names:
                current_state = UserStatus(self.current_state.get(user, UserStatus.Left.value))
                await self.set_user_to(user, UserStatus.Left, only_present=True)
                scene.change_group(name)
                await self.set_user_to(user, current_state, only_present=False)
                success = True
        if not success: return False
        self.current_group = name
        return True

    def get_groups(self) -> List[str]:
        """
        Returns the available group names
        :return:
        """
        tmp = {}
        for item in self.user_scenes.values():
            for group_name in item.group_names:
                tmp[group_name] = False
        return list(tmp.keys())

    def get_scene_map(self) -> dict:
        return {
            "connected": self.is_connected,
            "message_queue":self.message_queue.qsize(),
            "scenes":[{
                "name": name,
                "present": scene.enabled,
                "group": scene.current_group_name,
                "blinking":self.blinking_tasks.get(name, None) is not None,
                "all": [{
                    "name":x.itemName,
                    "enabled":x.enabled,
                    "subItems": [{
                        "name":xx.itemName,
                        "enabled":xx.enabled
                    } for kk, xx in x.current_subitems.items()]
                } for k, x in scene.current_subitems.items()]
            } for name, scene in self.user_scenes.items()]
        }

    def evaluate_batch_result(self, result: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
        self.logger.trace(f"Evaluating batch result {result}")
        failed_request_ids = {}
        for request_result in result["d"]["results"]:
            if request_result["requestStatus"]["code"] != 100 or not request_result["requestStatus"]["result"]:
                failed_request_ids[request_result["requestId"]] = request_result["requestStatus"]["comment"]
        return failed_request_ids
