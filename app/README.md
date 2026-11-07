# Nazra AI Android app

Accessible Flutter app for live camera streaming and spoken visual questions. The app has English and Arabic labels, large controls, hold to talk plus TalkBack friendly tap to record/stop controls, local settings, backend diagnostics, and server session history. Start streaming on the Camera screen, then use its Ask Nazra button to ask while the stream remains active.

## Contracts

- `GET /health` returns `{status, mock}`.
- `POST /ask` accepts multipart `audio` (16 kHz mono WAV) and `language` (`en` or `ar`), and returns `transcript`, `language`, `answer`, `frame_ids`, `confidence`.
- `GET /qa-history` returns newest first. This history is held in backend memory and resets on restart.
- WHIP publishes to `http://<host>:8889/phone/whip`. The app sends a full ICE gathered SDP offer, applies the answer, watches the peer connection, and deletes the WHIP session on stop.

The backend's `MOCK=1` answers are explicitly test data. Real answers require `MOCK=0` and the team's running vision pipeline. The app does not claim that a route or obstacle is safe.

## Run

From `D:\Projects\Nazra-AI\app` in PowerShell:

```powershell
& 'D:\Development\flutter\bin\flutter.bat' pub get
& 'D:\Development\flutter\bin\flutter.bat' analyze
& 'D:\Development\flutter\bin\flutter.bat' test
& 'D:\Development\flutter\bin\flutter.bat' devices
& 'D:\Development\flutter\bin\flutter.bat' run
```

On a physical phone, set **Backend URL** to `http://<computer-LAN-IP>:8000` and **WHIP URL** to `http://<computer-LAN-IP>:8889/phone/whip`. Use the same reachable network, open the host firewall ports 8000, 8889 TCP, and 8189 UDP, and configure MediaMTX `webrtcAdditionalHosts` with the host IP. The defaults `10.0.2.2` are for an Android emulator. Use HTTPS in deployed environments.

Check Arabic TTS voice availability on the phone. Camera and WHIP transport must be verified on a physical Android device against a running MediaMTX server; automated widget tests cannot prove media reaches MediaMTX.

## UI reference and accessibility

The supplied Nazra UI/UX image is the visual reference for the purple splash, three action cards on Home, dark live camera, processing and answer states, recent history, and segmented settings. The eye-and-sound mark is approximated with built-in Flutter icons. The app uses reusable `lib/ui/nazra_design.dart` widgets for the logo, action cards, navigation, and waves.

The reference shows thumbnail observations, but `/qa-history` exposes questions and answers without image URLs. History therefore uses searchable text cards and does not invent thumbnails or frame content. The camera screen retains explicit stream start/stop controls, and voice supports both hold-to-talk and large tap-to-start/tap-to-stop controls for TalkBack. Text size combines with Android's system font scale.

The debug APK build has not completed in this environment: the first attempt could not find the SDK until `ANDROID_HOME` was set, and the Gradle retry stalled without compiler output and was stopped. Run a device build with:

```powershell
$env:ANDROID_HOME = 'D:\Android\Sdk'
$env:ANDROID_SDK_ROOT = 'D:\Android\Sdk'
& 'D:\Development\flutter\bin\flutter.bat' run
```
