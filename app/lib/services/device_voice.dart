import 'dart:io';
import 'package:path_provider/path_provider.dart';
import 'package:record/record.dart';
import 'voice_controller.dart';

class DeviceVoiceRecorder implements VoiceRecorder {
  final AudioRecorder _recorder = AudioRecorder();
  String? _path;

  @override
  Future<String> start() async {
    if (!await _recorder.hasPermission()) throw StateError('Microphone permission is required.');
    final directory = await getTemporaryDirectory();
    _path = '${directory.path}${Platform.pathSeparator}nazra_question.wav';
    await _recorder.start(const RecordConfig(encoder: AudioEncoder.wav, sampleRate: 16000, numChannels: 1), path: _path!);
    return _path!;
  }

  @override
  Future<String?> stop() => _recorder.stop();

  @override
  Future<void> cancel() async {
    await _recorder.cancel();
    await deleteRecording();
  }

  Future<void> deleteRecording() async {
    if (_path != null) {
      final file = File(_path!);
      if (await file.exists()) await file.delete();
      _path = null;
    }
  }

  Future<void> dispose() async {
    await _recorder.dispose();
    await deleteRecording();
  }
}
