import 'dart:async';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:permission_handler/permission_handler.dart';

import 'main.dart';
import 'services/device_voice.dart';
import 'services/nazra_api.dart';
import 'services/whip_publisher.dart';
import 'services/speech_service.dart';
import 'services/voice_commands.dart';
import 'ui/face_guard.dart';
import 'ui/nazra_design.dart';

String spokenImageLanguage(String answer, String selected, String task) {
  if (task == 'read_text' && RegExp(r'[A-Za-z]').hasMatch(answer) &&
      !RegExp(r'[ء-ي]').hasMatch(answer)) {
    return 'en';
  }
  return selected;
}

class CameraModesScreen extends StatelessWidget {
  const CameraModesScreen({super.key, required this.settings});
  final AppSettings settings;
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(settings.t('camera'))),
    body: SafeArea(child: ListView(padding: const EdgeInsets.all(24), children: [
      NazraActionCard(icon: Icons.camera_alt, title: settings.t('captureMode'),
        subtitle: settings.t('captureSubtitle'), color: NazraColors.blue,
        onTap: () => Navigator.push(context, MaterialPageRoute(
          builder: (_) => CaptureAnswerScreen(settings: settings)))),
      const SizedBox(height: 18),
      NazraActionCard(icon: Icons.visibility, title: settings.t('liveMode'),
        subtitle: settings.t('liveSubtitle'), color: NazraColors.violet,
        onTap: () => Navigator.push(context, MaterialPageRoute(
          builder: (_) => LiveDescriptionScreen(settings: settings)))),
      const SizedBox(height: 24),
      Text(settings.t('warning'), textAlign: TextAlign.center),
    ])),
  );
}

class CaptureAnswerScreen extends StatefulWidget {
  const CaptureAnswerScreen({super.key, required this.settings, this.api,
    this.initialTask = 'describe', this.autoCapture = false});
  final AppSettings settings;
  final NazraApi? api;
  final String initialTask;
  final bool autoCapture;
  @override
  State<CaptureAnswerScreen> createState() => _CaptureAnswerScreenState();
}

class _CaptureAnswerScreenState extends State<CaptureAnswerScreen> with WidgetsBindingObserver {
  final camera = WhipPublisher();
  final tts = SpeechService.instance;
  final recorder = DeviceVoiceRecorder();
  Uint8List? captured;
  AskResult? result;
  CancelToken? token;
  String? error;
  bool ready = false;
  bool busy = false;
  bool recording = false;
  bool closed = false;
  bool announcedReady = false;
  bool autoCaptureUsed = false;
  bool listeningSuspended = false;
  late final NazraApi api = widget.api ?? NazraApi(widget.settings.apiUrl);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    camera.onStatus = (_) { if (mounted) setState(() {}); };
    _startPreview();
  }

  Future<void> _startPreview() async {
    try {
      await camera.initialize();
      final permission = await Permission.camera.request();
      if (!permission.isGranted) throw StateError(widget.settings.t('cameraPermission'));
      if (closed) return;
      await camera.startPreview();
      if (mounted) setState(() { ready = true; error = null; });
      if (widget.settings.spokenStatus && !announcedReady) {
        announcedReady = true;
        await tts.speak(widget.settings.t('cameraReady'), widget.settings.language,
          widget.settings.speechRate, remember: false);
      }
      if (widget.autoCapture && !autoCaptureUsed && captured == null && mounted && !closed) {
        autoCaptureUsed = true;
        await _submit();
      }
    } catch (e) {
      if (mounted) { setState(() => error = readableError(e, widget.settings.language)); await widget.settings.feedback(error: true); }
    }
  }

  Future<void> _speak(String answer) async {
    if (!widget.settings.speakAnswers) return;
    try {
      await tts.speak(answer, spokenImageLanguage(answer, widget.settings.language, widget.initialTask),
        widget.settings.speechRate);
    } catch (_) {
      if (mounted) setState(() => error = widget.settings.t('speechFailed'));
    }
  }

  Future<void> _submit({String? audioPath}) async {
    if (busy || widget.settings.apiUrl.isEmpty) {
      if (widget.settings.apiUrl.isEmpty) setState(() => error = widget.settings.t('configureServer'));
      return;
    }
    setState(() { busy = true; error = null; result = null; });
    final request = CancelToken();
    final elapsed = Stopwatch()..start();
    var audioDeleted = false;
    token = request;
    try {
      final image = captured ?? await camera.captureFrame();
      final captureMs = elapsed.elapsedMilliseconds;
      captured = image;
      await widget.settings.feedback(kind: FeedbackKind.capture);
      if (widget.settings.spokenStatus) {
        unawaited(tts.speak(widget.settings.t(widget.initialTask == 'read_text' ? 'readingText' : 'analyzingImage'),
          widget.settings.language, widget.settings.speechRate, remember: false));
      }
      final answer = await api.analyzeCapture(image, widget.settings.language,
        questionAudioPath: audioPath, task: widget.initialTask, cancelToken: request);
      debugPrint('NAZRA_CAPTURE_UI task=${widget.initialTask} capture_ms=$captureMs network_and_backend_ms=${elapsed.elapsedMilliseconds - captureMs} total_to_answer_ms=${elapsed.elapsedMilliseconds}');
      if (!mounted || closed) return;
      if (audioPath != null) {
        await recorder.deleteRecording();
        audioDeleted = true;
      }
      setState(() { result = answer; busy = false; });
      await _speak(answer.answer);
    } catch (e) {
      if (mounted && !closed) { setState(() => error = readableError(e, widget.settings.language)); await widget.settings.feedback(error: true); }
    } finally {
      if (audioPath != null && !audioDeleted) await recorder.deleteRecording();
      if (identical(token, request)) {
        token = null;
        if (mounted && !closed) setState(() => busy = false);
      }
    }
  }

  Future<void> _askImage() async {
    if (captured == null || busy) return;
    try {
      if (!recording) {
        HandsFreeController.instance.suspend();
        listeningSuspended = true;
        await HandsFreeController.instance.waitUntilIdle();
        await tts.stop();
        if (widget.settings.spokenStatus) {
          await tts.speak(widget.settings.t('recordingStarted'), widget.settings.language,
            widget.settings.speechRate, remember: false);
        }
        await recorder.start();
        await widget.settings.feedback(kind: FeedbackKind.recordingStart);
        if (mounted) setState(() { recording = true; error = null; });
      } else {
        final path = await recorder.stop();
        await widget.settings.feedback(kind: FeedbackKind.recordingStop);
        if (widget.settings.spokenStatus) {
          await tts.speak(widget.settings.t('recordingStopped'), widget.settings.language,
            widget.settings.speechRate, remember: false);
        }
        if (mounted) setState(() => recording = false);
        if (path != null) await _submit(audioPath: path);
        if (listeningSuspended) {
          HandsFreeController.instance.resume();
          listeningSuspended = false;
        }
      }
    } catch (e) {
      if (mounted) setState(() { recording = false; error = readableError(e, widget.settings.language); });
      if (listeningSuspended) {
        HandsFreeController.instance.resume();
        listeningSuspended = false;
      }
    }
  }

  Future<void> _close() async {
    closed = true;
    token?.cancel('Screen closed.');
    await tts.stop();
    await recorder.dispose();
    await camera.dispose();
    if (listeningSuspended) HandsFreeController.instance.resume();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      if (!closed) unawaited(_startPreview());
    } else {
      if (mounted) setState(() => ready = false);
      unawaited(camera.stop());
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    camera.onStatus = null;
    unawaited(_close());
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(widget.settings.t(widget.initialTask == 'read_text' ? 'readText' : 'captureMode'))),
    body: SafeArea(child: ListView(padding: const EdgeInsets.all(18), children: [
      ExcludeSemantics(child: SizedBox(height: 220, child: ClipRRect(borderRadius: BorderRadius.circular(20),
        child: ColoredBox(color: Colors.black, child: ready
          ? FaceGuard(capture: camera.captureFrame, child: RTCVideoView(camera.renderer, mirror: false))
          : const Center(child: CircularProgressIndicator()))))),
      Semantics(liveRegion: true, child: Text(widget.settings.t(ready ? 'cameraReady' : 'connecting'),
        textAlign: TextAlign.center)),
      const SizedBox(height: 16),
      if (busy) Semantics(liveRegion: true, child: Column(children: [
        const CircularProgressIndicator(), const SizedBox(height: 8),
        Text(widget.settings.t(widget.initialTask == 'read_text' ? 'readingText' : 'analyzingImage'))])),
      if (result != null) Semantics(liveRegion: true, child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 18),
        child: Text(result!.answer, textAlign: TextAlign.center,
          style: const TextStyle(fontSize: 24, fontWeight: FontWeight.bold)))),
      if (error != null) Semantics(liveRegion: true, child: Text(error!,
        style: TextStyle(color: Theme.of(context).colorScheme.error))),
      if (error != null && !ready) OutlinedButton(onPressed: _startPreview,
        child: Text(widget.settings.t('retry'))),
      if (error != null && captured != null && !busy) OutlinedButton(
        onPressed: _submit, child: Text(widget.settings.t('retry'))),
      const SizedBox(height: 12),
      FilledButton.icon(onPressed: ready && !busy && !recording && captured == null ? _submit : null,
        icon: const Icon(Icons.camera_alt), label: Text(widget.settings.t('capture'))),
      if (captured != null) ...[
        const SizedBox(height: 12),
        OutlinedButton.icon(onPressed: busy ? null : _askImage,
          icon: Icon(recording ? Icons.stop : Icons.mic),
          label: Text(widget.settings.t(recording ? 'stopRecord' : 'askImage'))),
        const SizedBox(height: 12),
        OutlinedButton.icon(onPressed: busy || recording ? null : () {
          setState(() { captured = null; result = null; error = null; });
        }, icon: const Icon(Icons.refresh), label: Text(widget.settings.t('captureAgain'))),
      ],
      if (result != null) OutlinedButton.icon(onPressed: () => _speak(result!.answer),
        icon: const Icon(Icons.volume_up), label: Text(widget.settings.t('playAnswer'))),
    ])),
  );
}

class LiveDescriptionScreen extends StatefulWidget {
  const LiveDescriptionScreen({super.key, required this.settings, this.api, this.autoStart = false});
  final AppSettings settings;
  final NazraApi? api;
  final bool autoStart;
  @override
  State<LiveDescriptionScreen> createState() => _LiveDescriptionScreenState();
}

class _LiveDescriptionScreenState extends State<LiveDescriptionScreen> with WidgetsBindingObserver {
  final camera = WhipPublisher();
  final tts = SpeechService.instance;
  late final NazraApi api = widget.api ?? NazraApi(widget.settings.apiUrl);
  Timer? timer;
  Timer? reconnectTimer;
  String? sessionId;
  String? answer;
  String? error;
  bool ready = false;
  bool busy = false;
  bool polling = false;
  bool paused = false;
  bool speaking = false;
  bool closed = false;
  bool foreground = true;
  bool recovering = false;
  int speechGeneration = 0;
  int generation = 0;
  int reconnectAttempts = 0;
  int pollFailures = 0;
  DateTime? nextPollAt;
  bool wantsLive = false;

  @override
  void initState() {
    super.initState();
    activeLiveCommand = _handleCommand;
    activeLiveIsPaused = () => paused;
    WidgetsBinding.instance.addObserver(this);
    camera.onStatus = (status) {
      if (status == StreamStatus.failed && sessionId != null && wantsLive) {
        unawaited(_recoverStream());
      }
      if (mounted) setState(() {});
    };
    camera.initialize().then((_) {
      if (mounted) { setState(() => ready = true); if (widget.autoStart) unawaited(_start()); }
    })
      .catchError((Object e) { if (mounted) setState(() => error = readableError(e, widget.settings.language)); });
  }

  Future<void> _start() async {
    if (busy || sessionId != null) return;
    wantsLive = true;
    final startGeneration = generation;
    if (widget.settings.apiUrl.isEmpty || widget.settings.whipUrl.isEmpty) {
      setState(() => error = widget.settings.t(widget.settings.apiUrl.isEmpty ? 'configureServer' : 'configureCamera'));
      return;
    }
    setState(() { busy = true; error = null; });
    try {
      final permission = await Permission.camera.request();
      if (!permission.isGranted) throw StateError(widget.settings.t('cameraPermission'));
      if (closed || !wantsLive || !foreground || generation != startGeneration) return;
      await camera.start(widget.settings.whipUrl);
      if (closed || !wantsLive || !foreground || generation != startGeneration) return;
      final deadline = DateTime.now().add(const Duration(seconds: 15));
      while (camera.status == StreamStatus.connecting && DateTime.now().isBefore(deadline)) {
        await Future<void>.delayed(const Duration(milliseconds: 250));
      }
      if (camera.status != StreamStatus.connected) throw StateError(widget.settings.t('iceFailed'));
      final started = await api.startLive(widget.settings.language);
      if (closed || !wantsLive || !foreground || generation != startGeneration) {
        await api.stopLive(started.sessionId!);
        return;
      }
      sessionId = started.sessionId;
      paused = false;
      reconnectAttempts = 0;
      pollFailures = 0;
      generation++;
      await widget.settings.feedback();
      if (widget.settings.spokenStatus) {
        await tts.speak(widget.settings.t('liveStarted'),
          widget.settings.language, widget.settings.speechRate, remember: false);
      }
      if (wantsLive && !closed && sessionId != null) {
        timer = Timer.periodic(const Duration(seconds: 5), (_) => unawaited(_poll()));
        unawaited(_poll());
      }
    } catch (e) {
      await camera.stop();
      if (mounted) {
        setState(() => error = e is DioException ? widget.settings.t('connectionLost')
          : e is StateError && e.toString().contains('permission')
            ? widget.settings.t('cameraPermission') : widget.settings.t('cameraUnavailable'));
        await widget.settings.feedback(error: true);
      }
      _scheduleReconnect();
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _poll() async {
    final id = sessionId;
    // Do not describe again while the last description is still being spoken: a new one would cut it off.
    if (id == null || polling || paused || closed || !wantsLive || speaking) return;
    if (nextPollAt != null && DateTime.now().isBefore(nextPollAt!)) return;
    polling = true;
    final elapsed = Stopwatch()..start();
    final requestGeneration = generation;
    try {
      if (camera.status != StreamStatus.connected) {
        unawaited(_recoverStream());
        return;
      }
      final frame = await camera.captureFrame();
      final captureMs = elapsed.elapsedMilliseconds;
      final update = await api.describeLiveFrame(id, frame);
      debugPrint('NAZRA_LIVE_UI status=${update.status} capture_ms=$captureMs network_and_backend_ms=${elapsed.elapsedMilliseconds - captureMs} total_to_answer_ms=${elapsed.elapsedMilliseconds}');
      if (!mounted || closed || paused || generation != requestGeneration) return;
      if (update.status != 'unavailable') {
        pollFailures = 0;
        nextPollAt = null;
      }
      if (update.status == 'description' && update.answer != null) {
        setState(() { answer = update.answer; error = null; });
        if (widget.settings.speakAnswers) {
          final currentSpeech = ++speechGeneration;
          speaking = true;
          if (mounted) setState(() {});
          unawaited(tts.speak(update.answer!, widget.settings.language,
            widget.settings.speechRate, automatic: true).whenComplete(() {
              if (currentSpeech == speechGeneration) {
                speaking = false;
                if (mounted) setState(() {});
              }
            }));
        }
      } else if (update.status == 'unavailable') {
        _backoffPoll(message: update.answer ?? widget.settings.t('failed'));
      } else if (update.status == 'waiting') {
        setState(() => error = widget.settings.t('waitingFrame'));
      }
    } catch (e) {
      if (e is DioException && e.response?.statusCode == 404 && wantsLive && !closed) {
        try {
          final replacement = await api.startLive(widget.settings.language);
          if (!wantsLive || closed || generation != requestGeneration) {
            await api.stopLive(replacement.sessionId!);
            return;
          }
          sessionId = replacement.sessionId;
          generation++;
          pollFailures = 0;
          nextPollAt = null;
          if (mounted) setState(() => error = widget.settings.t('connectedReady'));
        } catch (_) {
          _backoffPoll();
        }
      } else {
        _backoffPoll();
      }
    } finally {
      polling = false;
    }
  }

  void _backoffPoll({String? message}) {
    pollFailures = (pollFailures + 1).clamp(1, 5);
    nextPollAt = DateTime.now().add(retryDelay(pollFailures));
    if (mounted && !closed) setState(() => error = message ?? widget.settings.t('connectionLost'));
  }

  Future<void> _recoverStream() async {
    if (!wantsLive || closed || recovering) return;
    recovering = true;
    try {
      await _stop(userInitiated: false);
      if (mounted) setState(() => error = widget.settings.t('cameraUnavailable'));
      _scheduleReconnect();
    } finally {
      recovering = false;
    }
  }

  void _scheduleReconnect() {
    if (!wantsLive || closed || !foreground || reconnectTimer != null) return;
    final delay = retryDelay(reconnectAttempts + 1);
    reconnectAttempts = (reconnectAttempts + 1).clamp(1, 5);
    reconnectTimer = Timer(delay, () {
      reconnectTimer = null;
      if (wantsLive && !closed && sessionId == null) unawaited(_start());
    });
  }

  Future<void> _retry() async {
    nextPollAt = null;
    reconnectTimer?.cancel();
    reconnectTimer = null;
    if (sessionId != null) { await _poll(); }
    else { reconnectAttempts = 0; await _start(); }
  }

  Future<void> _pauseResume() async {
    final id = sessionId;
    if (id == null || busy) return;
    setState(() { busy = true; error = null; });
    try {
      if (paused) {
        await api.resumeLive(id);
        paused = false;
        unawaited(_poll());
      } else {
        paused = true;
        generation++;
        speechGeneration++;
        speaking = false;
        await tts.stop();
        await api.pauseLive(id);
        if (widget.settings.spokenStatus) {
          await tts.speak(widget.settings.t('livePaused'),
            widget.settings.language, widget.settings.speechRate, remember: false);
        }
      }
    } catch (e) {
      if (mounted) setState(() => error = readableError(e, widget.settings.language));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _stop({bool userInitiated = true}) async {
    if (userInitiated) {
      wantsLive = false;
      reconnectTimer?.cancel();
      reconnectTimer = null;
      reconnectAttempts = 0;
    }
    timer?.cancel();
    timer = null;
    generation++;
    speechGeneration++;
    speaking = false;
    final id = sessionId;
    sessionId = null;
    paused = false;
    answer = null;
    await tts.stop();
    try { if (id != null) await api.stopLive(id); } catch (_) { /* Session expires with backend. */ }
    await camera.stop();
    if (mounted) setState(() {});
  }

  Future<void> _ask() async {
    if (sessionId == null) return;
    if (!paused) await _pauseResume();
    await tts.stop();
    if (!mounted) return;
    await Navigator.push(context, MaterialPageRoute(builder: (_) => VoiceScreen(settings: widget.settings)));
    if (mounted && sessionId != null && paused) await _pauseResume();
  }

  Future<void> _handleCommand(ParsedCommand command) async {
    switch (command.intent) {
      case VoiceIntent.startLive:
        if (sessionId == null) await _start();
      case VoiceIntent.stopLive:
        await _stop();
      case VoiceIntent.pause:
        if (sessionId != null && !paused) await _pauseResume();
      case VoiceIntent.resume:
        if (sessionId != null && paused) await _pauseResume();
      case VoiceIntent.ask:
        await _ask();
      case VoiceIntent.describe:
      case VoiceIntent.readText:
        if (sessionId == null || busy) return;
        final wasPaused = paused;
        if (!paused) await _pauseResume();
        try {
          final image = await camera.captureFrame();
          final task = command.intent == VoiceIntent.readText ? 'read_text' : 'describe';
          final result = await api.analyzeCapture(image, widget.settings.language,
            task: task);
          if (!mounted || sessionId == null) return;
          setState(() => answer = result.answer);
          if (widget.settings.speakAnswers) {
            await tts.speak(result.answer,
              spokenImageLanguage(result.answer, widget.settings.language, task), widget.settings.speechRate);
          }
        } catch (e) {
          if (mounted) setState(() => error = readableError(e, widget.settings.language));
        } finally {
          if (!wasPaused && sessionId != null && paused) await _pauseResume();
        }
      default:
        break;
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      foreground = true;
      if (wantsLive && sessionId == null && !closed) _scheduleReconnect();
    } else if (wantsLive) {
      foreground = false;
      reconnectTimer?.cancel();
      reconnectTimer = null;
      unawaited(_stop(userInitiated: false));
    }
  }

  @override
  void dispose() {
    closed = true;
    wantsLive = false;
    reconnectTimer?.cancel();
    if (activeLiveCommand == _handleCommand) activeLiveCommand = null;
    activeLiveIsPaused = null;
    WidgetsBinding.instance.removeObserver(this);
    camera.onStatus = null;
    timer?.cancel();
    unawaited(_stop().then((_) => camera.dispose()));
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(widget.settings.t('liveMode'))),
    bottomNavigationBar: SafeArea(child: Padding(
      padding: const EdgeInsets.fromLTRB(18, 8, 18, 12),
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        if (sessionId == null) FilledButton.icon(onPressed: ready && !busy ? _start : null,
          icon: const Icon(Icons.play_arrow), label: Text(widget.settings.t('startLive')))
        else ...[
          FilledButton.icon(onPressed: busy ? null : _pauseResume,
            icon: Icon(paused ? Icons.play_arrow : Icons.pause),
            label: Text(widget.settings.t(paused ? 'resumeLive' : 'pauseLive'))),
          const SizedBox(height: 8),
          OutlinedButton.icon(onPressed: _ask, icon: const Icon(Icons.mic), label: Text(widget.settings.t('ask'))),
          const SizedBox(height: 8),
          OutlinedButton.icon(onPressed: _stop, icon: const Icon(Icons.stop), label: Text(widget.settings.t('stopLive'))),
        ],
      ]))),
    body: SafeArea(child: ListView(padding: const EdgeInsets.all(18), children: [
      ExcludeSemantics(child: SizedBox(height: 150, child: ClipRRect(borderRadius: BorderRadius.circular(20),
        child: ColoredBox(color: Colors.black, child: ready
          ? FaceGuard(capture: camera.captureFrame, child: RTCVideoView(camera.renderer, mirror: false))
          : const Center(child: CircularProgressIndicator()))))),
      const SizedBox(height: 14),
      Semantics(liveRegion: true, child: Text(sessionId == null ? widget.settings.t('idle')
        : paused ? widget.settings.t('paused') : widget.settings.t('connected'),
        textAlign: TextAlign.center, style: const TextStyle(fontSize: 20, fontWeight: FontWeight.bold))),
      if (busy || polling) const Center(child: CircularProgressIndicator()),
      if (answer != null) Semantics(liveRegion: true, child: Padding(padding: const EdgeInsets.all(16),
        child: Text(answer!, textAlign: TextAlign.center, style: const TextStyle(fontSize: 24)))),
      Text(speaking ? widget.settings.t('speaking') : widget.settings.t('audioIdle'), textAlign: TextAlign.center),
      if (error != null) Semantics(liveRegion: true, child: Text(error!,
        style: TextStyle(color: Theme.of(context).colorScheme.error))),
      if (error != null && !busy) OutlinedButton(onPressed: _retry,
        child: Text(widget.settings.t('retry'))),
      const SizedBox(height: 12),
      if (answer != null) OutlinedButton.icon(onPressed: () async {
        await tts.speak(answer!, widget.settings.language, widget.settings.speechRate);
      }, icon: const Icon(Icons.volume_up), label: Text(widget.settings.t('playAnswer'))),
      const SizedBox(height: 12), Text(widget.settings.t('warning'), textAlign: TextAlign.center),
    ])),
  );
}
