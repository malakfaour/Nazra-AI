import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

/// Where the backend is with the current question (from WS /events).
enum AnswerStage { idle, transcribing, searching, answering, done, error }

/// Listens to the backend's live progress events so the app can show
/// "Transcribing → Searching memory → Answering" and what Whisper heard, before the answer arrives.
class LiveEvents extends ChangeNotifier {
  LiveEvents(this.uri);

  final Uri uri;
  WebSocketChannel? _channel;
  StreamSubscription<dynamic>? _subscription;
  Timer? _retry;
  bool _closed = false;

  AnswerStage stage = AnswerStage.idle;

  /// The question as Whisper heard it (sent with the "searching" event).
  String? transcript;

  /// Stored frames the answer is being built from (ids, for thumbnails).
  List<int> frames = const [];

  void connect() {
    if (_closed) return;
    try {
      final channel = WebSocketChannel.connect(uri);
      _channel = channel;
      unawaited(channel.ready.then((_) {}, onError: (Object _) => _scheduleRetry()));
      _subscription = channel.stream.listen(_onMessage,
          onError: (Object _) => _scheduleRetry(), onDone: _scheduleRetry, cancelOnError: true);
    } catch (_) {
      _scheduleRetry();
    }
  }

  void _scheduleRetry() {
    unawaited(_subscription?.cancel());
    _subscription = null;
    _channel = null;
    if (_closed) return;
    _retry?.cancel();
    _retry = Timer(const Duration(seconds: 3), connect);
  }

  void _onMessage(dynamic raw) {
    Map<String, dynamic> message;
    try {
      message = jsonDecode(raw as String) as Map<String, dynamic>;
    } catch (_) {
      return;
    }
    final detail = message['detail'] is Map<String, dynamic> ? message['detail'] as Map<String, dynamic> : const <String, dynamic>{};
    switch (message['stage']) {
      case 'transcribing':
        stage = AnswerStage.transcribing;
        transcript = null;
        frames = const [];
      case 'searching':
        stage = AnswerStage.searching;
        transcript = detail['transcript'] as String? ?? transcript;
      case 'answering':
        stage = AnswerStage.answering;
        frames = ((detail['frames'] as List<dynamic>?) ?? const <dynamic>[]).map((id) => (id as num).toInt()).toList();
      case 'done':
        stage = AnswerStage.done;
      case 'error':
        stage = AnswerStage.error;
      default:
        return; // 'idle' and anything unknown: keep the last stage on screen
    }
    notifyListeners();
  }

  /// Call when a new question starts.
  void reset() {
    stage = AnswerStage.idle;
    transcript = null;
    frames = const [];
    notifyListeners();
  }

  @override
  void dispose() {
    _closed = true;
    _retry?.cancel();
    unawaited(_subscription?.cancel());
    unawaited(_channel?.sink.close());
    super.dispose();
  }
}
