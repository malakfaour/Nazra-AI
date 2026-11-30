import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';

import 'device_voice.dart';
import 'nazra_api.dart';
import 'speech_service.dart';

void voiceDebug(String message) {
  if (kDebugMode) debugPrint('NAZRA_VOICE $message');
}

enum VoiceCommandPhase { off, waiting, recording, processing, recognized, executing, unrecognized, error }

enum VoiceIntent { describe, startLive, stopLive, pause, resume, repeat,
  stopSpeaking, readText, ask, memory, openCamera, openMemory, home }

class ParsedCommand {
  const ParsedCommand(this.intent);
  final VoiceIntent intent;
}
ParsedCommand? parseCommand(String transcript) {
  var text = transcript.toLowerCase()
      .replaceAll(RegExp(r'[\u064b-\u065f\u0640]'), '')
      .replaceAll(RegExp('[أإآ]'), 'ا')
      .replaceAll('ى', 'ي')
      .replaceAll(RegExp(r'[^a-z0-9ء-ي]+'), ' ')
      .trim().replaceAll(RegExp(r'\s+'), ' ');
  text = text.replaceFirst(RegExp(r'^(?:hey )?(?:nazra|nazrah|nasra|nadra|نظرة|نظره|نضرة)(?: ai)? '), '');
  if (text.isEmpty) return null;
  bool matches(String pattern) => RegExp('^(?:$pattern)\$').hasMatch(text);
  if (matches(r'stop speaking|be quiet|اسكتي|سكتي|وقفي الكلام')) return const ParsedCommand(VoiceIntent.stopSpeaking);
  if (matches(r'stop(?: (?:the )?live(?: mode| description)?)?|stop describing|(?:ال)?ا?يقاف (?:ال)?(?:وضع (?:ال)?مباشر|وصف)|وقفي? (?:ال)?(?:وضع (?:ال)?مباشر|وصف)|اطفي? (?:ال)?مباشر|وقف')) {
    return const ParsedCommand(VoiceIntent.stopLive);
  }
  if (matches(r'start (?:the )?live(?: mode| description)?|begin live description|(?:ال)?ت?شغ[يل]{1,3} (?:ال)?(?:وضع (?:ال)?مباشر|وصف)|بلشي? (?:ال)?وصف|ا?بد[اءئي]{0,3} (?:ال)?(?:وصف|وضع (?:ال)?مباشر)')) {
    return const ParsedCommand(VoiceIntent.startLive);
  }
  if (matches(r'pause(?: (?:the )?live(?: mode| description)?)?|وقفي? مؤقتا|ايقاف مؤقت')) return const ParsedCommand(VoiceIntent.pause);
  if (matches(r'resume(?: (?:the )?live(?: mode| description)?)?|continue(?: live description)?|كملي|تابعي')) return const ParsedCommand(VoiceIntent.resume);
  if (matches(r'repeat|say it again|عيدي(?: الجواب)?|كرري')) return const ParsedCommand(VoiceIntent.repeat);
  if (matches(r'go home|home|الرئيسية|روحي عالرئيسية')) return const ParsedCommand(VoiceIntent.home);
  if (matches(r'open (?:visual )?memory|visual memory|افتحي? الذاكرة|الذاكرة')) return const ParsedCommand(VoiceIntent.openMemory);
  if (matches(r'open camera|افتحي? الكاميرا')) return const ParsedCommand(VoiceIntent.openCamera);
  if (matches(r'ask nazra|ask a question|اسالي نظرة|اسال نظرة')) return const ParsedCommand(VoiceIntent.ask);
  if (matches(r'read (?:this |the )?text|read the sign|اقراي? (?:هال|ال)?نص|شو مكتوب')) return const ParsedCommand(VoiceIntent.readText);
  if (matches(r'describe(?: my surroundings| what you see)?|what is in front of me|what s in front of me|شو (?:في )?قدامي|صفي(?: شو قدامي)?|وصفي')) {
    return const ParsedCommand(VoiceIntent.describe);
  }
  if (RegExp(r'^(?:where did i last see|when did i last see|did i see|وين اخر مرة شفت|امتى اخر مرة شفت) .+').hasMatch(text)) {
    return const ParsedCommand(VoiceIntent.memory);
  }
  if (RegExp(r'^(?:find (?:my |the )?|where is (?:my |the )?|وين |دوري على )[^ ]+(?: .+)?$').hasMatch(text)) {
    return const ParsedCommand(VoiceIntent.memory);
  }
  return null;
}

bool soundsLikeOwnSpeech(String transcript, String? spoken) {
  if (spoken == null) return false;
  String compact(String value) => value.toLowerCase()
      .replaceAll(RegExp(r'[^a-z0-9ء-ي]'), '');
  final heard = compact(transcript);
  final said = compact(spoken);
  return heard.length >= 6 && said.contains(heard);
}

/// Foreground, explicitly enabled short recordings; no background wake-word claim.
class HandsFreeController extends ChangeNotifier {
  HandsFreeController._() : _recorder = DeviceVoiceRecorder(), _transcriber = null,
      _recordWindow = const Duration(seconds: 4), _errorBackoff = const Duration(seconds: 2);
  HandsFreeController._test(this._recorder, this._transcriber, this._recordWindow, this._errorBackoff);
  @visibleForTesting
  factory HandsFreeController.forTesting({required CommandRecorder recorder,
      required Future<String> Function(String path, String language) transcribe,
      Duration recordWindow = const Duration(milliseconds: 10),
      Duration errorBackoff = const Duration(milliseconds: 10)}) =>
      HandsFreeController._test(recorder, transcribe, recordWindow, errorBackoff);
  static final HandsFreeController instance = HandsFreeController._();
  final CommandRecorder _recorder;
  final Future<String> Function(String path, String language)? _transcriber;
  final Duration _recordWindow;
  final Duration _errorBackoff;
  bool enabled = false;
  bool listening = false;
  bool processing = false;
  VoiceCommandPhase phase = VoiceCommandPhase.off;
  int _suspensions = 0;
  bool get suspended => _suspensions > 0;
  bool _running = false;
  Future<void>? _cancelOperation;
  Future<String>? _startOperation;
  int _generation = 0;
  VoiceIntent? _lastIntent;
  DateTime? _lastDispatchAt;
  String? error;
  String language = 'en';
  String apiUrl = '';
  Future<void> Function(ParsedCommand command, String audioPath)? onCommand;
  void Function()? onPermissionDenied;

  void configure({required String backend, required String locale}) {
    apiUrl = backend;
    language = locale;
  }

  void _setPhase(VoiceCommandPhase value) {
    if (phase == value && value == VoiceCommandPhase.waiting) return;
    phase = value;
    listening = value == VoiceCommandPhase.recording;
    processing = value == VoiceCommandPhase.processing || value == VoiceCommandPhase.executing;
    voiceDebug('state=${value.name} enabled=$enabled suspended=$suspended');
    notifyListeners();
  }

  Future<void> enable() async {
    if (enabled) return;
    if (apiUrl.isEmpty) {
      error = language == 'ar' ? 'أضف عنوان الخادم في الإعدادات أولاً.'
          : 'Set the server address in Settings before enabling voice commands.';
      _setPhase(VoiceCommandPhase.error);
      return;
    }
    enabled = true;
    error = null;
    _setPhase(VoiceCommandPhase.waiting);
    _generation++;
    unawaited(_loop(_generation));
  }

  Future<void> disable() async {
    enabled = false;
    _generation++;
    _setPhase(VoiceCommandPhase.off);
    await _recorder.cancel();
  }

  void suspend() {
    _suspensions++;
    voiceDebug('suspension count=$_suspensions');
    _setPhase(enabled ? VoiceCommandPhase.waiting : VoiceCommandPhase.off);
    _cancelOperation = () async {
      try { await _startOperation; } catch (_) { /* The loop reports start failures. */ }
      await _recorder.cancel();
    }();
  }

  Future<void> waitUntilIdle() async { await _cancelOperation; }

  void resume() {
    if (_suspensions > 0) _suspensions--;
    voiceDebug('resume suspension count=$_suspensions');
    _setPhase(enabled ? VoiceCommandPhase.waiting : VoiceCommandPhase.off);
    if (enabled && !_running) unawaited(_loop(_generation));
  }

  Future<void> _loop(int generation) async {
    if (_running) return;
    _running = true;
    try {
      while (enabled && generation == _generation) {
        if (suspended || apiUrl.isEmpty) {
          _setPhase(VoiceCommandPhase.waiting);
          await Future<void>.delayed(const Duration(milliseconds: 500));
          continue;
        }
        try {
          final speechEpoch = SpeechService.instance.speechEpoch;
          final speakingAtStart = SpeechService.instance.speaking;
          final recording = Stopwatch()..start();
          final start = _recorder.start();
          _startOperation = start;
          await start;
          _startOperation = null;
          if (suspended || !enabled || generation != _generation) {
            await _recorder.cancel();
            continue;
          }
          error = null;
          _setPhase(VoiceCommandPhase.recording);
          await Future<void>.delayed(_recordWindow);
          if (!enabled || suspended || generation != _generation) {
            await _recorder.cancel();
            continue;
          }
          final path = await _recorder.stop();
          recording.stop();
          _setPhase(VoiceCommandPhase.processing);
          if (path == null) continue;
          var bytes = -1;
          try { bytes = await File(path).length(); } catch (_) { /* Test recorder or deleted file. */ }
          final valid = await _recorder.containsSpeech(path);
          voiceDebug('recording duration_ms=${recording.elapsedMilliseconds} bytes=$bytes valid=$valid');
          if (!valid) {
            await _recorder.deleteRecording();
            _setPhase(VoiceCommandPhase.waiting);
            continue;
          }
          // Commands may be English while the UI is Arabic (or the reverse).
          final transcript = await (_transcriber?.call(path, 'auto') ?? NazraApi(apiUrl).transcribe(path, 'auto'));
          voiceDebug('transcription success transcript=${transcript.trim()}');
          final command = parseCommand(transcript);
          voiceDebug('match=${command?.intent.name ?? "none"}');
          final speechChanged = SpeechService.instance.speechEpoch != speechEpoch;
          final speechControl = command?.intent == VoiceIntent.stopSpeaking || command?.intent == VoiceIntent.pause;
          if (command == null) {
            _setPhase(VoiceCommandPhase.unrecognized);
            await Future<void>.delayed(const Duration(milliseconds: 700));
          } else if (onCommand != null && enabled && !suspended && generation == _generation &&
              (!(speechChanged || speakingAtStart || SpeechService.instance.speaking) || speechControl) &&
              !soundsLikeOwnSpeech(transcript, SpeechService.instance.recentUtterance)) {
            final now = DateTime.now();
            final duplicate = _lastIntent == command.intent && _lastDispatchAt != null &&
                now.difference(_lastDispatchAt!) < const Duration(seconds: 3);
            if (duplicate) {
              voiceDebug('duplicate command suppressed intent=${command.intent.name}');
            } else {
              _lastIntent = command.intent;
              _lastDispatchAt = now;
              _setPhase(VoiceCommandPhase.recognized);
              _setPhase(VoiceCommandPhase.executing);
              voiceDebug('dispatch intent=${command.intent.name}');
              await onCommand!(command, path);
              voiceDebug('handler completed intent=${command.intent.name}');
              await Future<void>.delayed(const Duration(milliseconds: 400));
            }
          } else {
            voiceDebug('dispatch skipped enabled=$enabled suspended=$suspended generation_ok=${generation == _generation} handler=${onCommand != null} speech_changed=$speechChanged own_speech=${soundsLikeOwnSpeech(transcript, SpeechService.instance.recentUtterance)}');
          }
          await _recorder.deleteRecording();
          if (enabled && generation == _generation) _setPhase(VoiceCommandPhase.waiting);
        } catch (e) {
          _startOperation = null;
          error = readableError(e, language);
          voiceDebug('error=$e');
          if (error!.contains('Microphone permission') || error!.contains('إذن الميكروفون')) {
            enabled = false;
            onPermissionDenied?.call();
          }
          _setPhase(VoiceCommandPhase.error);
          await _recorder.cancel();
          await Future<void>.delayed(_errorBackoff);
        }
      }
    } finally {
      _running = false;
      _setPhase(enabled ? VoiceCommandPhase.waiting : VoiceCommandPhase.off);
      if (enabled && generation != _generation) unawaited(_loop(_generation));
    }
  }
}
