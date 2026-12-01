import 'package:flutter/foundation.dart';
import 'package:audioplayers/audioplayers.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'nazra_api.dart';

/// One TTS queue for explicit answers, live descriptions, and short status cues.
class SpeechService extends ChangeNotifier {
  SpeechService._();
  static final SpeechService instance = SpeechService._();
  final FlutterTts _tts = FlutterTts();
  AudioPlayer? _playerInstance;
  AudioPlayer get _player => _playerInstance ??= AudioPlayer(); // created on first use
  /// Backend address (set from the settings). English and Arabic are spoken by the laptop's Piper voice through
  /// POST /tts, so the phone needs no installed voice. If that fails, the phone's own voice is used.
  String serverUrl = '';
  /// Piper (laptop voice) is switched off: everything is spoken by the phone's own voice, as before.
  /// Set to true to use POST /tts again (needs the Piper voices on the laptop).
  static const bool useServerVoice = false;
  int _generation = 0;
  int get speechEpoch => _generation;
  bool speaking = false;
  bool explicitAnswerActive = false;
  String? lastAnswer;
  String? recentUtterance;
  String lastLanguage = 'en';
  double lastRate = 0.5;

  Future<void> speak(String text, String language, double rate,
      {bool automatic = false, bool remember = true}) async {
    if (text.trim().isEmpty || (automatic && explicitAnswerActive)) return;
    final generation = ++_generation;
    recentUtterance = text;
    if (!automatic) explicitAnswerActive = true;
    if (remember) {
      lastAnswer = text;
      lastLanguage = language;
      lastRate = rate;
    }
    try {
      await _tts.stop();
      await _playerInstance?.stop();
      if (generation != _generation) return;
      if (await _speakWithServer(text, language, rate, generation)) return;
      if (generation != _generation) return;
      await _tts.awaitSpeakCompletion(true);
      await _tts.setLanguage(language == 'ar' ? 'ar' : 'en-US');
      await _tts.setSpeechRate(rate);
      if (generation != _generation) return;
      speaking = true;
      notifyListeners();
      await _tts.speak(text);
    } finally {
      if (generation == _generation) {
        speaking = false;
        if (!automatic) explicitAnswerActive = false;
        notifyListeners();
      }
    }
  }

  /// True when the server voice handled this utterance (played, or superseded by a newer one).
  Future<bool> _speakWithServer(String text, String language, double rate, int generation) async {
    if (!useServerVoice || serverUrl.isEmpty) return false;
    final lang = language == 'ar' ? 'ar' : 'en';
    try {
      final wav = await NazraApi(serverUrl).tts(text, lang);
      if (generation != _generation) return true;
      final player = _player;
      await player.setPlaybackRate((rate / 0.5).clamp(0.5, 2.0).toDouble());
      final finished = player.onPlayerStateChanged
          .firstWhere((s) => s == PlayerState.completed || s == PlayerState.stopped);
      await player.play(BytesSource(wav, mimeType: 'audio/wav'));
      speaking = true;
      notifyListeners();
      await finished.timeout(const Duration(seconds: 90), onTimeout: () => PlayerState.stopped); // never hang
      return true;
    } catch (_) {
      return false; // server voice unavailable: fall back to the phone's voice
    }
  }

  Future<void> repeat() async {
    final answer = lastAnswer;
    if (answer != null) await speak(answer, lastLanguage, lastRate);
  }

  Future<void> stop() async {
    _generation++;
    speaking = false;
    explicitAnswerActive = false;
    notifyListeners();
    await _tts.stop();
    await _playerInstance?.stop();
  }

  Future<void> pause() async {
    _generation++;
    speaking = false;
    notifyListeners();
    await _tts.pause();
    await _playerInstance?.pause();
  }

  Future<void> resume() async {
    // Flutter TTS does not expose a portable resume method; replay the last answer.
    await repeat();
  }
}
