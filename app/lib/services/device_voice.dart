import 'dart:io';
import 'package:path_provider/path_provider.dart';
import 'package:record/record.dart';
import 'voice_controller.dart';

abstract class CommandRecorder implements VoiceRecorder {
  Future<bool> containsSpeech(String path);
  Future<void> deleteRecording();
}

class DeviceVoiceRecorder implements CommandRecorder {
  final AudioRecorder _recorder = AudioRecorder();
  String? _path;
  bool _recording = false;
  bool _disposed = false;

  @override
  Future<String> start() async {
    if (_disposed) throw StateError('Recorder is closed. Open Ask Nazra again.');
    if (_recording) throw StateError('Recording is already active.');
    if (!await _recorder.hasPermission()) throw StateError('Microphone permission is required. Enable it in Android settings.');
    if (!await _recorder.isEncoderSupported(AudioEncoder.wav)) {
      throw StateError('WAV recording is unavailable on this device.');
    }
    final directory = await getTemporaryDirectory();
    _path = '${directory.path}${Platform.pathSeparator}nazra_question_${DateTime.now().microsecondsSinceEpoch}.wav';
    try {
      await _recorder.start(const RecordConfig(encoder: AudioEncoder.wav, sampleRate: 16000, numChannels: 1), path: _path!);
      _recording = true;
    } catch (_) {
      try { await _recorder.cancel(); } catch (_) { /* Preserve the original error. */ }
      await deleteRecording();
      rethrow;
    }
    return _path!;
  }

  @override
  Future<String?> stop() async {
    if (!_recording) return null;
    _recording = false;
    try {
      final path = await _recorder.stop();
      if (path == null || !await File(path).exists() || await File(path).length() <= 44) {
        throw StateError('Recording was empty. Please try again.');
      }
      return path;
    } catch (_) {
      await deleteRecording();
      rethrow;
    }
  }

  @override
  Future<void> cancel() async {
    try {
      if (_recording) {
        _recording = false;
        await _recorder.cancel();
      }
    } finally {
      await deleteRecording();
    }
  }

  @override
  Future<void> deleteRecording() async {
    if (_path != null) {
      final file = File(_path!);
      if (await file.exists()) await file.delete();
      _path = null;
    }
  }

  /// Short command recordings are PCM WAV. Ignore low energy chunks before STT.
  @override
  Future<bool> containsSpeech(String path) async {
    final bytes = await File(path).readAsBytes();
    if (bytes.length < 44) return false;
    var energy = 0.0;
    var count = 0;
    for (var i = 44; i + 1 < bytes.length; i += 16) {
      final sample = (bytes[i] | (bytes[i + 1] << 8)).toSigned(16);
      energy += sample * sample;
      count++;
    }
    return count > 0 && energy / count > 120 * 120;
  }

  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    try {
      await cancel();
    } finally {
      try { await _recorder.dispose(); } finally { await deleteRecording(); }
    }
  }
}
