import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter/services.dart';
import 'package:dio/dio.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:nazra/main.dart';
import 'package:nazra/camera_modes_screen.dart';
import 'package:nazra/services/nazra_api.dart';
import 'package:nazra/services/voice_controller.dart';
import 'package:nazra/services/voice_commands.dart';
import 'package:nazra/services/speech_service.dart';

class FakeRecorder implements VoiceRecorder {
  bool cancelled = false;
  @override Future<String> start() async => 'question.wav';
  @override Future<String?> stop() async => 'question.wav';
  @override Future<void> cancel() async { cancelled = true; }
}

class SlowRecorder implements VoiceRecorder {
  final ready = Completer<String>();
  bool cancelled = false;
  @override Future<String> start() => ready.future;
  @override Future<String?> stop() async => 'question.wav';
  @override Future<void> cancel() async { cancelled = true; }
}

class FakeHistoryApi extends NazraApi {
  FakeHistoryApi(this.responses) : super('http://example.test');
  final List<Future<List<QaItem>> Function()> responses;
  int calls = 0;
  @override
  Future<List<QaItem>> history() => responses[calls++]();
}

QaItem exampleItem() => QaItem.fromJson({
  'id': 1, 'asked_at': '2026-11-08T12:00:00Z', 'transcript': 'Where is the door?',
  'answer': 'It is ahead.', 'language': 'en', 'confidence': 0.6, 'frame_ids': [1],
});

void main() {
  testWidgets('home actions and settings navigation', (tester) async {
    final settings = AppSettings();
    await tester.pumpWidget(NazraApp(settings: settings));
    await tester.tap(find.text('Get started'));
    await tester.pumpAndSettle();
    expect(find.text('Describe My Surroundings'), findsOneWidget);
    expect(find.text('Read Text'), findsOneWidget);
    expect(find.text('Find an Object'), findsNothing);
    await tester.scrollUntilVisible(find.text('Ask Nazra'), 150);
    expect(find.text('Ask Nazra'), findsOneWidget);
    await tester.tap(find.byTooltip('Settings'));
    await tester.pumpAndSettle();
    expect(find.byType(SettingsScreen), findsOneWidget);
    expect(find.text('Language'), findsOneWidget);
  });

  testWidgets('language switching changes direction and labels', (tester) async {
    final settings = AppSettings()..language = 'ar';
    await tester.pumpWidget(NazraApp(settings: settings));
    await tester.tap(find.text('ابدأ الآن'));
    await tester.pumpAndSettle();
    expect(find.text('صف ما حولي'), findsOneWidget);
    expect(Directionality.of(tester.element(find.text('صف ما حولي'))), TextDirection.rtl);
  });

  testWidgets('multiple background states do not strand hands-free listening', (tester) async {
    final settings = AppSettings();
    await tester.pumpWidget(NazraApp(settings: settings));
    await tester.tap(find.text('Get started'));
    await tester.pumpAndSettle();
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    expect(HandsFreeController.instance.suspended, isTrue);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    expect(HandsFreeController.instance.suspended, isFalse);
  });

  testWidgets('home offers direct live mode in English and Arabic', (tester) async {
    final settings = AppSettings();
    await tester.pumpWidget(NazraApp(settings: settings));
    await tester.tap(find.text('Get started'));
    await tester.pumpAndSettle();
    expect(find.text('Describe My Surroundings'), findsOneWidget);
    expect(find.text('Read Text'), findsOneWidget);
    settings.language = 'ar';
    settings.notifyListeners();
    await tester.pumpAndSettle();
    expect(find.text('صف ما حولي'), findsOneWidget);
    expect(find.text('اقرأ النص'), findsOneWidget);
  });

  testWidgets('primary actions expose descriptive TalkBack labels', (tester) async {
    final semantics = tester.ensureSemantics();
    await tester.pumpWidget(NazraApp(settings: AppSettings()));
    await tester.tap(find.text('Get started'));
    await tester.pumpAndSettle();
    expect(find.bySemanticsLabel('Describe My Surroundings. Open the camera and describe what is visible'), findsOneWidget);
    expect(find.bySemanticsLabel('Read Text. Capture a page or sign and hear its words'), findsOneWidget);
    semantics.dispose();
  });

  testWidgets('live voice commands dispatch to the active camera controller', (tester) async {
    final settings = AppSettings();
    await tester.pumpWidget(NazraApp(settings: settings));
    await tester.tap(find.text('Get started'));
    await tester.pumpAndSettle();
    final received = <VoiceIntent>[];
    activeLiveCommand = (command) async { received.add(command.intent); };
    await handleVoiceCommand(settings, const ParsedCommand(VoiceIntent.startLive), 'unused.wav');
    await handleVoiceCommand(settings, const ParsedCommand(VoiceIntent.pause), 'unused.wav');
    await handleVoiceCommand(settings, const ParsedCommand(VoiceIntent.resume), 'unused.wav');
    await handleVoiceCommand(settings, const ParsedCommand(VoiceIntent.stopLive), 'unused.wav');
    expect(received, [VoiceIntent.startLive, VoiceIntent.pause, VoiceIntent.resume, VoiceIntent.stopLive]);
    activeLiveCommand = null;
  });

  testWidgets('start-live command opens the existing live screen with auto-start', (tester) async {
    final settings = AppSettings();
    await tester.pumpWidget(NazraApp(settings: settings));
    await tester.tap(find.text('Get started'));
    await tester.pumpAndSettle();
    activeLiveCommand = null;
    await handleVoiceCommand(settings, const ParsedCommand(VoiceIntent.startLive), 'unused.wav');
    await tester.pump(const Duration(milliseconds: 500));
    final screen = tester.widget<LiveDescriptionScreen>(find.byType(LiveDescriptionScreen, skipOffstage: false));
    expect(screen.autoStart, isTrue);
  });

  testWidgets('settings language control updates visible labels', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final settings = AppSettings();
    await tester.pumpWidget(NazraApp(settings: settings));
    await tester.tap(find.text('Get started'));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Settings'));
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
    final live = LiveResult.fromJson({'status': 'description', 'language': 'ar',
      'session_id': 'abc', 'answer': 'باب.'});
    expect(live.answer, 'باب.');
    expect(live.sessionId, 'abc');
  });

  test('English and Arabic wake commands route without guessing', () {
    expect(parseCommand('Nazra, start live mode')?.intent, VoiceIntent.startLive);
    expect(parseCommand('Nazra, stop live mode')?.intent, VoiceIntent.stopLive);
    expect(parseCommand('Nazra, pause')?.intent, VoiceIntent.pause);
    expect(parseCommand('Nazra, resume')?.intent, VoiceIntent.resume);
    expect(parseCommand('Nazra, repeat')?.intent, VoiceIntent.repeat);
    expect(parseCommand('Nazra, stop speaking')?.intent, VoiceIntent.stopSpeaking);
    expect(parseCommand('Nazra, read this text')?.intent, VoiceIntent.readText);
    expect(parseCommand('Nazra, where did I last see my bag?')?.intent, VoiceIntent.memory);
    expect(parseCommand('Nazra, find my keys')?.intent, VoiceIntent.memory);
    expect(parseCommand('Nazra, open camera')?.intent, VoiceIntent.openCamera);
    expect(parseCommand('Nazra, open memory')?.intent, VoiceIntent.openMemory);
    expect(parseCommand('Nazra, go home')?.intent, VoiceIntent.home);
    expect(parseCommand('Nazra, stop')?.intent, VoiceIntent.stopLive);
    expect(parseCommand('نظرة، شغلي الوضع المباشر')?.intent, VoiceIntent.startLive);
    expect(parseCommand('نظرة، بلشي الوصف')?.intent, VoiceIntent.startLive);
    expect(parseCommand('نظرة، وقفي الوضع المباشر')?.intent, VoiceIntent.stopLive);
    expect(parseCommand('نظرة، وقفي الوصف')?.intent, VoiceIntent.stopLive);
    expect(parseCommand('نظرة، وقفي مؤقتاً')?.intent, VoiceIntent.pause);
    expect(parseCommand('نظرة، كمّلي')?.intent, VoiceIntent.resume);
    expect(parseCommand('نظرة، عيدي')?.intent, VoiceIntent.repeat);
    expect(parseCommand('نظرة، سكتي')?.intent, VoiceIntent.stopSpeaking);
    expect(parseCommand('نظرة، اقرأي هالنص')?.intent, VoiceIntent.readText);
    expect(parseCommand('نظرة، اقرأي النص')?.intent, VoiceIntent.readText);
    expect(parseCommand('نظرة، شو في قدامي؟')?.intent, VoiceIntent.describe);
    expect(parseCommand('نظرة، وين آخر مرة شفت شنطتي؟')?.intent, VoiceIntent.memory);
    expect(parseCommand('What is this?'), isNull);
    expect(parseCommand('Nazra, play music'), isNull);
    expect(parseCommand('Nazra, where is my bag?')?.intent, VoiceIntent.memory);
    expect(soundsLikeOwnSpeech('Nazra stop speaking', 'The sign reads Nazra stop speaking'), isTrue);
    expect(soundsLikeOwnSpeech('نظرة سكتي', 'اللافتة تقول نظرة سكتي'), isTrue);
    expect(soundsLikeOwnSpeech('Nazra stop speaking', 'A chair is in front of you'), isFalse);
  });

  test('vibration preference controls haptic calls', () async {
    final methods = <String>[];
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
      .setMockMethodCallHandler(SystemChannels.platform, (call) async {
        methods.add(call.method);
        return null;
      });
    final settings = AppSettings()..vibration = false;
    await settings.feedback(kind: FeedbackKind.capture);
    expect(methods, isEmpty);
    settings.vibration = true;
    await settings.feedback(kind: FeedbackKind.recordingStart);
    await settings.feedback(kind: FeedbackKind.recordingStop);
    await settings.feedback(kind: FeedbackKind.capture);
    await settings.feedback(error: true);
    expect(methods.where((method) => method == 'HapticFeedback.vibrate').length, 4);
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
      .setMockMethodCallHandler(SystemChannels.platform, null);
  });

  testWidgets('large text keeps main action usable', (tester) async {
    final settings = AppSettings()..textScale = 1.5;
    await tester.pumpWidget(NazraApp(settings: settings));
    await tester.tap(find.text('Get started'));
    await tester.pumpAndSettle();
    expect(find.text('Describe My Surroundings'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  test('shared TTS supports repeat, pause, and stop without separate players', () async {
    final calls = <String>[];
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
      .setMockMethodCallHandler(const MethodChannel('flutter_tts'), (call) async {
        calls.add(call.method);
        return 1;
      });
    final speech = SpeechService.instance;
    await speech.speak('A door.', 'en', 0.5);
    await speech.repeat();
    await speech.pause();
    await speech.stop();
    expect(calls.where((name) => name == 'speak').length, 2);
    expect(calls, contains('pause'));
    expect(calls.last, 'stop');
    expect(speech.lastAnswer, 'A door.');
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
      .setMockMethodCallHandler(const MethodChannel('flutter_tts'), null);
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

  test('stop waits for recording start, and disposal cancels recording', () async {
    final recorder = SlowRecorder();
    var submits = 0;
    final voice = VoiceController(recorder, (_) async { submits++; });
    final starting = voice.start();
    final stopping = voice.stopAndSubmit();
    recorder.ready.complete('question.wav');
    await starting;
    await stopping;
    expect(submits, 1);
    expect(voice.phase, VoicePhase.answered);

    final second = VoiceController(FakeRecorder(), (_) async {});
    await second.start();
    await second.dispose();
    expect(second.phase, VoicePhase.idle);
  });

  test('settings persist language and server addresses', () async {
    SharedPreferences.setMockInitialValues({});
    final settings = AppSettings();
    settings.language = 'ar';
    settings.apiUrl = 'http://192.168.1.2:8000';
    settings.speechRate = 0.7;
    settings.vibration = false;
    settings.voiceCommands = true;
    await settings.save();
    final loaded = AppSettings();
    await loaded.load();
    expect(loaded.language, 'ar');
    expect(loaded.apiUrl, 'http://192.168.1.2:8000');
    expect(loaded.speechRate, 0.7);
    expect(loaded.vibration, false);
    expect(loaded.voiceCommands, true);
  });

  testWidgets('history opens empty, refreshes and searches', (tester) async {
    final api = FakeHistoryApi([
      () async => [],
      () async => [exampleItem()],
    ]);
    await tester.pumpWidget(MaterialApp(home: HistoryScreen(settings: AppSettings(), api: api)));
    await tester.pumpAndSettle();
    expect(find.text('No questions yet.'), findsOneWidget);
    await tester.tap(find.byTooltip('Refresh'));
    await tester.pumpAndSettle();
    expect(find.text('Where is the door?'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'stairs');
    await tester.pump();
    expect(find.text('No questions yet.'), findsOneWidget);
  });

  testWidgets('unavailable history shows error and retries', (tester) async {
    final api = FakeHistoryApi([
      () async => throw DioException(requestOptions: RequestOptions(path: '/qa-history'), type: DioExceptionType.connectionTimeout),
      () async => [exampleItem()],
    ]);
    await tester.pumpWidget(MaterialApp(home: HistoryScreen(settings: AppSettings(), api: api)));
    await tester.pumpAndSettle();
    expect(find.textContaining('did not respond in time'), findsOneWidget);
    await tester.tap(find.text('Refresh'));
    await tester.pumpAndSettle();
    expect(find.text('Where is the door?'), findsOneWidget);
  });

  test('connection and timeout errors are actionable', () {
    final options = RequestOptions(path: '/ask');
    expect(readableError(DioException(requestOptions: options, type: DioExceptionType.connectionTimeout)), contains('address'));
    expect(readableError(DioException(requestOptions: options, type: DioExceptionType.connectionError)), contains('LAN IP'));
    expect(readableError(DioException(requestOptions: options, type: DioExceptionType.connectionError), 'ar'), contains('تعذّر الاتصال'));
    expect(isTemporaryConnectionError(DioException(requestOptions: options, type: DioExceptionType.connectionError)), isTrue);
    expect(retryDelay(0), const Duration(seconds: 1));
    expect(retryDelay(3), const Duration(seconds: 8));
    expect(retryDelay(20), const Duration(seconds: 16));
  });
}

