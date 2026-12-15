from enum import Enum


class RequestType(Enum):
    GetSceneList = "GetSceneList"
    SetSceneItemEnabled = "SetSceneItemEnabled"
    GetSceneItemList = "GetSceneItemList"
    GetInputSettings = "GetInputSettings"
    CreateInput = "CreateInput"
    RemoveSceneItem = "RemoveSceneItem"
    GetSceneItemTransform="GetSceneItemTransform"
    SetSceneItemTransform="SetSceneItemTransform"
    CreateScene="CreateScene"