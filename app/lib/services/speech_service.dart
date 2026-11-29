import 'package:flutter/foundation.dart';
import 'package:flutter_tts/flutter_tts.dart';

/// One TTS queue for explicit answers, live descriptions, and short status cues.
class SpeechService extends ChangeNotifier {
  SpeechService._();
  static final SpeechService instance = SpeechService._();
  final FlutterTts _tts = FlutterTts();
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
  }

  Future<void> pause() async {
    _generation++;
    speaking = false;
    notifyListeners();
    await _tts.pause();
  }

  Future<void> resume() async {
    // Flutter TTS does not expose a portable resume method; replay the last answer.
    await repeat();
  }
}
