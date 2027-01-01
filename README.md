[![Build Cross-Platform Releases](https://github.com/NightKey/ts6-obs-bridge/actions/workflows/release.yml/badge.svg?branch=stable)](https://github.com/NightKey/ts6-obs-bridge/actions/workflows/release.yml "Stable release")
[![Build Cross-Platform Releases](https://github.com/NightKey/ts6-obs-bridge/actions/workflows/release.yml/badge.svg?branch=beta)](https://github.com/NightKey/ts6-obs-bridge/actions/workflows/release.yml "Beta release")

# Team Speak 6 - OBS Bridge
This is a Utility created for a streamer friend.
When a user that you have everything already set up for in OBS, joins or leaves the Team Speak channel, the icons will behave as expected.
When you mute a user, you can have a `muted` state to them so you can visibly silence them. When someone is quiet, blinking can be set up for them.

When started, a web UI will be hosted by default on http://127.0.0.1:12345. This can be changed later.
> [!IMPORTANT]
> The UI was created with Gemini, as I'm not a UI developer.

![main_page](resources/main_page.png)

If the ports and IPs are correct, you just need to fill in the password for OBS.

## Auto-connect
With the auto-connect toggle, you can enable the autoconnection to the setup OBS and Team Speak websocket.
When enabled, the two connect buttons will be swapped to a "connect all" button.

![connect_all](resources/connect_all.png)

In this mode, the application will try to reconnect every 5 seconds when a connection is dropped.

## Blinking
When needed, you can set up blink time and blinking interval values. When set up, it will use blink interval to switch between `quiet` and `blinking`.
If the user talks or is muted, nothing will happen.

![blinking](resources/blinking.png)

## User mute behavior
With this setting, you can set how the program should handle when a user mutes themselves. 
Two options are available:
 - Left - The user will be treated as if they left your channel, hiding all their images.
 - Muted - The user will be treated as if you muted them, showing the 'Muted' image if available.

![usermutebehaviour](resources/teamspeak_usermutebehavior.png)

## Speaking Animations
These settings enable two more user state. `startSpeaking` (30 ms before `speaking` state is set) and `stopSpeaking` (30 ms before `quiet` state is set).

![speakinganimation](resources/speaking_animations.png)

## WebUI Settings
This page allows you to change the host and port of the web UI. When clicking on Update, the UI will restart, and after 2 seconds,
you will be redirected to the new page.

![webui_settings](resources/webui_settings.png)

## Team Speak

For Team Speak, when you click on connect, the application will request an API key from Team Speak.

![teamspeak_settings](resources/teamspeak_settings.png)

You will need to allow the application to create an API key for it, and save it to the application's database.

![teamspeak_allow](resources/teamspeak_allow.png)

When connected you will be able to click on the "CONNECTED" marker to open a diagnostic page for the connection with basic information.

![teamspeak_page](resources/teamspeak_page.png)

On the page, you can re-initialize the teams speak connection if needed. 

![teamspeak_new_user](resources/teamspeak_new_user.png)

When a user has no scene in OBS, but is present on team speak, instead of a state badge, there will be a button to create a scene for the user. 
The new scene will contain all the items the app can handle listed under the [OBS](#obs) section with the recommended naming.

## OBS
In OBS you will need to create a scene for every user with the name `ts6-obs-[USERNAME]` Where `[USERNAME]` should be the exact username on Team Speak.
Under this scene you can set up the following sources:
 - [[ANYTHING]-[:GROUPNAME:]-muted](#muted)
 - [[ANYTHING]-[:GROUPNAME:]-speaking](#speaking)
 - [[ANYTHING]-[:GROUPNAME:]-quiet](#quiet)
 - [[ANYTHING]-[:GROUPNAME:]-[muted/speaking/quiet]-blinking](#blinking)
 - [[ANYTHING]-[:GROUPNAME:]-[startSpeaking/stopSpeaking]](#speaking-animations) _Optional states for Speaking Animations_

Where `[ANYTHING]` is filtered out so you can have multiple scenes set up for multiple users. For ease of use, `[USERNAME]` is recommended. 
And [:GROUPNAME:] is used for grouping together states for events (for example user-:Halloween:-quiet) where `-:` and `:-` are used as separator. 
Later in the UI you will be able to set global group to show for every user.

> [!INFO]
> This group setting will only be valid while the program is not closed. When no group name is set, those will be assigned to the "default" group.

![obs_scenes](resources/obs_scenes.png)

### muted
This image will be shown, when you mute the given user or deafen yourself.

### speaking
This image will be shown, when the user speaks.

### quiet
This image will be shown, when the user is quiet.

### blinking
This image will be shown, when blinking is enabled. It is not required to have a blinking version for all states.

When connected you will be able to click on the "CONNECTED" marker to open a diagnostic page for the connection with basic information.

![obs_page](resources/obs_page.png)

On this page, you will be able to see all scenes with the correct names, and all images under each scene.
The inactive marker will change, when the user connects to your room on Team Speak.
The `queue` shows how many requests are waiting to be red by the connector for diagnostics porpoises.

The reload button will re-initialize the OBS connection, re-loading all available scenes.

### New group
For having different groups for users, you can click on the "+" button next to the group selector to add a new group.

![obs_new_group](resources/obs_new_group.png)

If a user does not have a group, a crossed icon will be shown.

![obs_only_default](resources/obs_only_default.png)

By clicking on it, we can create a new group for them with the selected group name.
The group will be visible in OBS with the "default" group's images.

![obs_new_group_added](resources/obs_new_group_added.png)

> [!INFO]
> The creation of a new group always uses the default group as a starting point

On an error during copying the default scene items, the error will be shown and the potentially created bad copies will be deleted automatically.
