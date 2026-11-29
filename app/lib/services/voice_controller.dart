enum VoicePhase { idle, starting, recording, stopping, uploading, answered, error }

abstract class VoiceRecorder {
  Future<String> start();
  Future<String?> stop();
  Future<void> cancel();
}

class VoiceController {
  VoiceController(this.recorder, this.submit, {this.errorFormatter});
  final VoiceRecorder recorder;
  final Future<void> Function(String path) submit;
  final String Function(Object)? errorFormatter;
  VoicePhase phase = VoicePhase.idle;
  String? error;
  void Function()? onChanged;
  Future<void>? _startOperation;
  Future<void>? _submitOperation;
  bool _disposed = false;

  void _change(VoicePhase next) {
    phase = next;
    if (!_disposed) onChanged?.call();
  }

  void _fail(Object exception) {
    error = errorFormatter?.call(exception) ?? exception.toString();
    _change(VoicePhase.error);
  }

  Future<void> start() {
    if (_disposed || phase == VoicePhase.starting || phase == VoicePhase.recording ||
        phase == VoicePhase.stopping || phase == VoicePhase.uploading) {
      return _startOperation ?? Future<void>.value();
    }
    error = null;
    _change(VoicePhase.starting);
    final operation = () async {
      try {
        await recorder.start();
        _change(VoicePhase.recording);
      } catch (exception) {
        _fail(exception);
      }
    }();
    _startOperation = operation;
    return operation;
  }

  Future<void> stopAndSubmit() async {
    if (phase == VoicePhase.starting) await _startOperation;
    if (_disposed || phase != VoicePhase.recording) return;
    _change(VoicePhase.stopping);
    final operation = () async {
      try {
        final path = await recorder.stop();
        if (path == null) throw StateError('No recording was saved. Please try again.');
        _change(VoicePhase.uploading);
        await submit(path);
        _change(VoicePhase.answered);
      } catch (exception) {
        _fail(exception);
      }
    }();
    _submitOperation = operation;
    await operation;
  }

  Future<void> cancel() async {
    if (phase == VoicePhase.starting) await _startOperation;
    if (phase != VoicePhase.recording) return;
    _change(VoicePhase.stopping);
    try {
      await recorder.cancel();
      _change(VoicePhase.idle);
    } catch (exception) {
      _fail(exception);
    }
  }

  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    onChanged = null;
    if (phase == VoicePhase.starting || phase == VoicePhase.recording) {
      await cancel();
    }
    await _submitOperation;
  }
}
