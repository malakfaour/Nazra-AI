enum VoicePhase { idle, recording, uploading, answered, error }

abstract class VoiceRecorder {
  Future<String> start();
  Future<String?> stop();
  Future<void> cancel();
}

class VoiceController {
  VoiceController(this.recorder, this.submit);
  final VoiceRecorder recorder;
  final Future<void> Function(String path) submit;
  VoicePhase phase = VoicePhase.idle;
  String? error;
  void Function()? onChanged;

  void _change(VoicePhase next) {
    phase = next;
    onChanged?.call();
  }

  Future<void> start() async {
    if (phase == VoicePhase.recording || phase == VoicePhase.uploading) return;
    error = null;
    try {
      await recorder.start();
      _change(VoicePhase.recording);
    } catch (e) {
      error = e.toString();
      _change(VoicePhase.error);
    }
  }

  Future<void> stopAndSubmit() async {
    if (phase != VoicePhase.recording) return;
    try {
      final path = await recorder.stop();
      if (path == null) throw StateError('No recording was saved.');
      _change(VoicePhase.uploading);
      await submit(path);
      _change(VoicePhase.answered);
    } catch (e) {
      error = e.toString();
      _change(VoicePhase.error);
    }
  }

  Future<void> cancel() async {
    if (phase != VoicePhase.recording) return;
    await recorder.cancel();
    _change(VoicePhase.idle);
  }
}
