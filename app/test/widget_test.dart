import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:nazra/main.dart';
import 'package:nazra/services/nazra_api.dart';
import 'package:nazra/services/voice_controller.dart';

class FakeRecorder implements VoiceRecorder {
  bool cancelled = false;
  @override Future<String> start() async => 'question.wav';
  @override Future<String?> stop() async => 'question.wav';
  @override Future<void> cancel() async { cancelled = true; }
}

void main() {
  testWidgets('home actions and settings navigation', (tester) async {
    final settings = AppSettings();
    await tester.pumpWidget(NazraApp(settings: settings));
    await tester.tap(find.text('Get started'));
    await tester.pumpAndSettle();
    expect(find.text('Start camera'), findsOneWidget);
    expect(find.text('Ask Nazra'), findsOneWidget);
    await tester.tap(find.text('Settings'));
    await tester.pumpAndSettle();
    expect(find.byType(SettingsScreen), findsOneWidget);
    expect(find.text('Language'), findsOneWidget);
  });

  testWidgets('language switching changes direction and labels', (tester) async {
    final settings = AppSettings()..language = 'ar';
    await tester.pumpWidget(NazraApp(settings: settings));
    await tester.tap(find.text('ابدأ الآن'));
    await tester.pumpAndSettle();
    expect(find.text('ابدأ الكاميرا'), findsOneWidget);
    expect(Directionality.of(tester.element(find.text('ابدأ الكاميرا'))), TextDirection.rtl);
  });

  testWidgets('settings language control updates visible labels', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final settings = AppSettings();
    await tester.pumpWidget(NazraApp(settings: settings));
    await tester.tap(find.text('Get started'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Settings'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('العربية'));
    await tester.pumpAndSettle();
    expect(settings.language, 'ar');
    expect(find.text('الإعدادات'), findsWidgets);
  });

  test('API models parse backend fields', () {
    final item = QaItem.fromJson({'id': 4, 'asked_at': '2026-11-07T12:00:00Z', 'transcript': 'Where?', 'answer': 'A door.', 'language': 'en', 'confidence': 0.7, 'frame_ids': [3]});
    expect(item.result.answer, 'A door.');
    expect(item.result.confidence, 0.7);
  });

  test('voice transitions, cancel and submit', () async {
    final recorder = FakeRecorder();
    var submitted = false;
    final voice = VoiceController(recorder, (_) async { submitted = true; });
    await voice.start();
    expect(voice.phase, VoicePhase.recording);
    await voice.cancel();
    expect(recorder.cancelled, true);
    await voice.start();
    await voice.stopAndSubmit();
    expect(submitted, true);
    expect(voice.phase, VoicePhase.answered);
  });

  test('voice submission failure becomes error', () async {
    final voice = VoiceController(FakeRecorder(), (_) async => throw StateError('offline'));
    await voice.start();
    await voice.stopAndSubmit();
    expect(voice.phase, VoicePhase.error);
    expect(voice.error, contains('offline'));
  });

  test('settings persist language and server addresses', () async {
    SharedPreferences.setMockInitialValues({});
    final settings = AppSettings();
    settings.language = 'ar';
    settings.apiUrl = 'http://192.168.1.2:8000';
    await settings.save();
    final loaded = AppSettings();
    await loaded.load();
    expect(loaded.language, 'ar');
    expect(loaded.apiUrl, 'http://192.168.1.2:8000');
  });
}

