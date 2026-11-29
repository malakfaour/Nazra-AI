import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:nazra/services/device_voice.dart';
import 'package:nazra/services/voice_commands.dart';

class FakeCommandRecorder implements CommandRecorder {
  int starts = 0;
  int cancellations = 0;
  bool valid = true;
  Object? startError;
  @override Future<String> start() async {
    starts++;
    if (startError != null) throw startError!;
    return 'fake.wav';
  }
  @override Future<String?> stop() async => 'fake.wav';
  @override Future<void> cancel() async { cancellations++; }
  @override Future<bool> containsSpeech(String path) async => valid;
  @override Future<void> deleteRecording() async {}
}

Future<void> waitFor(bool Function() condition) async {
  for (var i = 0; i < 100; i++) {
    if (condition()) return;
    await Future<void>.delayed(const Duration(milliseconds: 10));
  }
  fail('Timed out waiting for voice-command state');
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  test('English commands accept optional wake word and common wording', () {
    final cases = <String, VoiceIntent>{
      'Nazra, start live mode': VoiceIntent.startLive,
      'Start live mode': VoiceIntent.startLive,
      'Start live description!': VoiceIntent.startLive,
      'Nasra start live description': VoiceIntent.startLive,
      'Nazra AI, start the live mode': VoiceIntent.startLive,
      'Nadra, start live mode': VoiceIntent.startLive,
      'Describe my surroundings': VoiceIntent.describe,
      'Nazra, pause live mode': VoiceIntent.pause,
      'Pause live description': VoiceIntent.pause,
      'Pause the live mode': VoiceIntent.pause,
      'Resume live mode': VoiceIntent.resume,
      'Stop live mode': VoiceIntent.stopLive,
      'Stop describing': VoiceIntent.stopLive,
      'Read text': VoiceIntent.readText,
      'Ask Nazra': VoiceIntent.ask,
      'Open visual memory': VoiceIntent.openMemory,
    };
    for (final entry in cases.entries) {
      expect(parseCommand(entry.key)?.intent, entry.value, reason: entry.key);
    }
  });

  test('Lebanese Arabic and unrelated speech', () {
    final cases = <String, VoiceIntent>{
      'نظرة، بلشي الوصف': VoiceIntent.startLive,
      'نظرة، وقفي الوصف': VoiceIntent.stopLive,
      'نظرة، شو في قدامي؟': VoiceIntent.describe,
      'نظرة، اقرأي النص': VoiceIntent.readText,
      'نظرة، كملي': VoiceIntent.resume,
      'نظرة، عيدي الجواب': VoiceIntent.repeat,
    };
    for (final entry in cases.entries) {
      expect(parseCommand(entry.key)?.intent, entry.value, reason: entry.key);
    }
    for (final speech in ['', '   ', 'I will start live mode tomorrow',
      'Please read text later', 'Nazra play music']) {
      expect(parseCommand(speech), isNull, reason: speech);
    }
  });

  test('listener records, transcribes, dispatches once and suppresses duplicates', () async {
    final recorder = FakeCommandRecorder();
    final phases = <VoiceCommandPhase>[];
    final commands = <VoiceIntent>[];
    final hints = <String>[];
    final listener = HandsFreeController.forTesting(recorder: recorder,
      transcribe: (_, hint) async { hints.add(hint); return 'Start live mode'; });
    listener.configure(backend: 'http://example.test', locale: 'ar');
    listener.addListener(() => phases.add(listener.phase));
    listener.onCommand = (command, _) async { commands.add(command.intent); };
    await listener.enable();
    await waitFor(() => recorder.starts >= 3);
    await listener.disable();
    expect(commands, [VoiceIntent.startLive]);
    expect(hints, everyElement('auto'));
    expect(phases, containsAllInOrder([VoiceCommandPhase.recording,
      VoiceCommandPhase.processing, VoiceCommandPhase.recognized,
      VoiceCommandPhase.executing]));
    expect(listener.phase, VoiceCommandPhase.off);
    expect(recorder.cancellations, greaterThan(0));
  });

  test('transcription failure recovers and silence avoids backend transcription', () async {
    final recorder = FakeCommandRecorder()..valid = false;
    var calls = 0;
    final phases = <VoiceCommandPhase>[];
    final commands = <VoiceIntent>[];
    final listener = HandsFreeController.forTesting(recorder: recorder,
      transcribe: (_, _) async {
        calls++;
        if (calls == 1) throw StateError('transcription failed');
        return 'Pause live description';
      });
    listener.configure(backend: 'http://example.test', locale: 'en');
    listener.addListener(() => phases.add(listener.phase));
    listener.onCommand = (command, _) async { commands.add(command.intent); };
    await listener.enable();
    await waitFor(() => recorder.starts >= 2);
    expect(calls, 0);
    recorder.valid = true;
    await waitFor(() => commands.isNotEmpty);
    await listener.disable();
    expect(calls, greaterThanOrEqualTo(2));
    expect(phases, contains(VoiceCommandPhase.error));
    expect(commands, [VoiceIntent.pause]);
  });

  test('empty transcript reports unrecognized without dispatch', () async {
    final phases = <VoiceCommandPhase>[];
    final listener = HandsFreeController.forTesting(recorder: FakeCommandRecorder(),
      transcribe: (_, _) async => '');
    listener.configure(backend: 'http://example.test', locale: 'en');
    listener.addListener(() => phases.add(listener.phase));
    var dispatched = false;
    listener.onCommand = (_, _) async { dispatched = true; };
    await listener.enable();
    await waitFor(() => phases.contains(VoiceCommandPhase.unrecognized));
    await listener.disable();
    expect(dispatched, isFalse);
  });

  test('microphone permission failure disables listener and reports error', () async {
    final recorder = FakeCommandRecorder()
      ..startError = StateError('Microphone permission is required.');
    final listener = HandsFreeController.forTesting(recorder: recorder,
      transcribe: (_, _) async => 'Start live mode');
    listener.configure(backend: 'http://example.test', locale: 'en');
    var denied = false;
    listener.onPermissionDenied = () { denied = true; };
    await listener.enable();
    await waitFor(() => denied);
    expect(listener.enabled, isFalse);
    expect(listener.phase, VoiceCommandPhase.error);
    expect(recorder.cancellations, greaterThan(0));
  });

  test('disabling during transcription prevents a stale command', () async {
    final transcript = Completer<String>();
    final listener = HandsFreeController.forTesting(recorder: FakeCommandRecorder(),
      transcribe: (_, _) => transcript.future);
    listener.configure(backend: 'http://example.test', locale: 'en');
    var dispatched = false;
    listener.onCommand = (_, _) async { dispatched = true; };
    await listener.enable();
    await waitFor(() => listener.phase == VoiceCommandPhase.processing);
    await listener.disable();
    transcript.complete('Start live mode');
    await Future<void>.delayed(const Duration(milliseconds: 30));
    expect(dispatched, isFalse);
    expect(listener.phase, VoiceCommandPhase.off);
  });
}
