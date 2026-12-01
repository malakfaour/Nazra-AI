import 'dart:async';
import 'dart:typed_data';
import 'package:dio/dio.dart';

class AskResult {
  const AskResult({required this.transcript, required this.answer, required this.language, required this.confidence,
    this.frameIds = const []});
  final String transcript;
  final String answer;
  final String language;
  final double confidence;
  /// Stored camera frames the answer was based on (face-blurred on the server).
  final List<int> frameIds;

  factory AskResult.fromJson(Map<String, dynamic> json) => AskResult(
    transcript: json['transcript'] as String,
    answer: json['answer'] as String,
    language: json['language'] as String,
    confidence: (json['confidence'] as num).toDouble(),
    frameIds: ((json['frame_ids'] as List<dynamic>?) ?? const <dynamic>[]).map((id) => (id as num).toInt()).toList(),
  );
}

/// Home-screen memory card (GET /memory/summary).
class MemorySummary {
  const MemorySummary({required this.visionOnline, required this.framesRecent, this.latestFrameId,
    this.latestFrameAt, this.recentObjects = const [], this.questionsToday = 0});
  final bool visionOnline;
  final int framesRecent;
  final int? latestFrameId;
  final DateTime? latestFrameAt;
  final List<String> recentObjects;
  final int questionsToday;

  factory MemorySummary.fromJson(Map<String, dynamic> json) => MemorySummary(
    visionOnline: json['vision_online'] as bool? ?? false,
    framesRecent: (json['frames_recent'] as num?)?.toInt() ?? 0,
    latestFrameId: (json['latest_frame_id'] as num?)?.toInt(),
    latestFrameAt: json['latest_frame_at'] == null ? null : DateTime.tryParse(json['latest_frame_at'] as String),
    recentObjects: ((json['recent_objects'] as List<dynamic>?) ?? const <dynamic>[]).map((o) => o.toString()).toList(),
    questionsToday: (json['questions_today'] as num?)?.toInt() ?? 0,
  );
}

class QaItem {
  const QaItem({required this.id, required this.askedAt, required this.result});
  final int id;
  final DateTime askedAt;
  final AskResult result;

  factory QaItem.fromJson(Map<String, dynamic> json) => QaItem(
    id: json['id'] as int,
    askedAt: DateTime.parse(json['asked_at'] as String),
    result: AskResult.fromJson(json),
  );
}

class HealthResult {
  const HealthResult({required this.mock});
  final bool mock;
}

class InvalidHealthResponse implements Exception {
  const InvalidHealthResponse();
  @override
  String toString() => 'The server returned an invalid health response. Check the backend URL.';
}

class InvalidMemorySummaryResponse implements Exception {
  const InvalidMemorySummaryResponse();
  @override
  String toString() => 'The backend returned an invalid visual memory status.';
}

class LiveResult {
  const LiveResult({required this.status, required this.language, this.sessionId, this.answer});
  final String status;
  final String language;
  final String? sessionId;
  final String? answer;
  factory LiveResult.fromJson(Map<String, dynamic> json) => LiveResult(
    status: json['status'] as String, language: json['language'] as String,
    sessionId: json['session_id'] as String?, answer: json['answer'] as String?,
  );
}

class NazraApi {
  NazraApi(String baseUrl, {Dio? dio}) : _dio = dio ?? Dio(BaseOptions(
    connectTimeout: const Duration(seconds: 8),
    sendTimeout: const Duration(seconds: 30),
    receiveTimeout: const Duration(seconds: 75),
  )), baseUrl = baseUrl.replaceAll(RegExp(r'/$'), '');
  final Dio _dio;
  final String baseUrl;

  Future<HealthResult> health({Duration timeout = const Duration(seconds: 12)}) async {
    final response = await _dio.get<dynamic>('$baseUrl/health',
      options: Options(receiveTimeout: const Duration(seconds: 5)))
      .timeout(timeout);
    final data = response.data;
    if (data is! Map || data['status'] != 'ok' || data['mock'] is! bool) {
      throw const InvalidHealthResponse();
    }
    return HealthResult(mock: data['mock'] as bool);
  }

  Future<AskResult> ask(String audioPath, String language, {CancelToken? cancelToken}) async {
    final token = cancelToken ?? CancelToken();
    final timer = Timer(const Duration(seconds: 90), () => token.cancel('Question request timed out.'));
    try {
    final body = FormData.fromMap({
      'audio': await MultipartFile.fromFile(audioPath, filename: 'question.wav', contentType: DioMediaType('audio', 'wav')),
      'language': language,
    });
    final response = await _dio.post<Map<String, dynamic>>('$baseUrl/ask', data: body, cancelToken: token);
    return AskResult.fromJson(response.data!);
    } finally {
      timer.cancel();
    }
  }

  Future<List<QaItem>> history() async {
    final response = await _dio.get<List<dynamic>>('$baseUrl/qa-history');
    return response.data!.map((item) => QaItem.fromJson(item as Map<String, dynamic>)).toList();
  }

  Future<MemorySummary> memorySummary() async {
    final response = await _dio.get<dynamic>('$baseUrl/memory/summary',
      options: Options(receiveTimeout: const Duration(seconds: 8)))
      .timeout(const Duration(seconds: 12));
    final data = response.data;
    if (data is! Map<String, dynamic> || data['vision_online'] is! bool ||
        data['frames_recent'] is! num || data['questions_today'] is! num) {
      throw const InvalidMemorySummaryResponse();
    }
    return MemorySummary.fromJson(data);
  }

  /// A stored, face-blurred camera frame served by the backend.
  String frameImageUrl(int id, {bool thumb = true}) => '$baseUrl/frames/$id/image${thumb ? '?thumb=true' : ''}';

  /// WebSocket address of the backend's live progress events (WS /events).
  Uri eventsUri() {
    final base = Uri.parse(baseUrl);
    return base.replace(scheme: base.scheme == 'https' ? 'wss' : 'ws', path: '${base.path}/events');
  }

  Future<AskResult> analyzeCapture(Uint8List image, String language, {String? questionAudioPath,
      String task = 'describe', CancelToken? cancelToken}) async {
    final fields = <String, dynamic>{
      'image': MultipartFile.fromBytes(image, filename: 'capture.png', contentType: DioMediaType('image', 'png')),
      'language': language,
      'task': task,
      if (questionAudioPath != null) 'question_audio': await MultipartFile.fromFile(
        questionAudioPath, filename: 'question.wav', contentType: DioMediaType('audio', 'wav')),
    };
    final body = FormData.fromMap(fields);
    final response = await _dio.post<Map<String, dynamic>>('$baseUrl/capture/analyze', data: body, cancelToken: cancelToken);
    return AskResult.fromJson(response.data!);
  }

  Future<LiveResult> startLive(String language) async => LiveResult.fromJson(
    (await _dio.post<Map<String, dynamic>>('$baseUrl/live/start', data: FormData.fromMap({'language': language}))).data!);
  Future<LiveResult> nextLive(String id) async => LiveResult.fromJson(
    (await _dio.get<Map<String, dynamic>>('$baseUrl/live/$id/next')).data!);
  Future<LiveResult> describeLiveFrame(String id, Uint8List image) async => LiveResult.fromJson(
    (await _dio.post<Map<String, dynamic>>('$baseUrl/live/$id/frame',
      data: FormData.fromMap({'image': MultipartFile.fromBytes(image,
        filename: 'live.png', contentType: DioMediaType('image', 'png'))}))).data!);
  Future<LiveResult> pauseLive(String id) async => LiveResult.fromJson(
    (await _dio.post<Map<String, dynamic>>('$baseUrl/live/$id/pause')).data!);
  Future<LiveResult> resumeLive(String id) async => LiveResult.fromJson(
    (await _dio.post<Map<String, dynamic>>('$baseUrl/live/$id/resume')).data!);
  Future<void> stopLive(String id) async { await _dio.delete<void>('$baseUrl/live/$id'); }

  /// Piper text to speech on the laptop (POST /tts): a WAV the phone can play without any installed voice.
  Future<Uint8List> tts(String text, String language) async {
    final response = await _dio.post<List<int>>('$baseUrl/tts',
      data: {'text': text, 'language': language},
      options: Options(responseType: ResponseType.bytes, receiveTimeout: const Duration(seconds: 30)));
    return Uint8List.fromList(response.data!);
  }

  Future<String> transcribe(String audioPath, String language) async {
    final body = FormData.fromMap({
      'audio': await MultipartFile.fromFile(audioPath, filename: 'command.wav',
        contentType: DioMediaType('audio', 'wav')),
      'language': language,
    });
    final response = await _dio.post<Map<String, dynamic>>('$baseUrl/transcribe', data: body);
    return response.data!['text'] as String;
  }
}

bool isTemporaryConnectionError(DioException error) =>
    error.type == DioExceptionType.connectionError ||
    error.type == DioExceptionType.connectionTimeout ||
    error.type == DioExceptionType.receiveTimeout ||
    error.response?.statusCode == 502 || error.response?.statusCode == 503;

Duration retryDelay(int attempt) => Duration(seconds: 1 << attempt.clamp(0, 4).toInt());

String readableError(Object error, [String language = 'en']) {
  if (error is TimeoutException) {
    return language == 'ar'
      ? 'انتهت مهلة الاتصال بالخادم. تحقق من عنوانه وشبكة Wi-Fi.'
      : 'Connection check timed out. Check the backend address and Wi-Fi.';
  }
  if (error is InvalidHealthResponse) {
    return language == 'ar'
      ? 'استجابة فحص الخادم غير صحيحة. تحقق من عنوان الخادم.'
      : error.toString();
  }
  if (language == 'ar' && error.toString().contains('Microphone permission')) {
    return 'إذن الميكروفون مطلوب. فعّله من إعدادات أندرويد.';
  }
  if (error is DioException) {
    final status = error.response?.statusCode;
    if (status == 404) {
      return language == 'ar'
        ? 'صفحة /health غير موجودة على هذا العنوان. تحقق من عنوان خادم Nazra والمنفذ 8000.'
        : 'No /health route at this address. Check the Nazra backend URL and port 8000.';
    }
    if (language == 'ar') {
      if (error.type == DioExceptionType.cancel) return 'أُلغي الطلب. حاول مجددًا.';
      if (status != null) return 'أعاد الخادم خطأ $status. حاول مجددًا.';
      if (error.type == DioExceptionType.connectionTimeout || error.type == DioExceptionType.sendTimeout ||
          error.type == DioExceptionType.receiveTimeout) {
        return 'الخادم لا يستجيب. تحقّق من العنوان والاتصال.';
      }
      return 'تعذّر الاتصال بالخادم. تحقّق من عنوان الكمبيوتر وشبكة Wi-Fi.';
    }
    if (error.type == DioExceptionType.cancel && error.message?.contains('timed out') == true) {
      return 'The question took too long. Check the server and try again.';
    }
    if (error.type == DioExceptionType.connectionTimeout || error.type == DioExceptionType.sendTimeout ||
        error.type == DioExceptionType.receiveTimeout) {
      return 'The server did not respond in time. Check its address and network.';
    }
    if (error.type == DioExceptionType.cancel) return 'Request cancelled.';
    if (status != null) return 'Server returned HTTP $status. Please try again.';
    return 'Could not reach the server. Use its computer LAN IP in Settings and check Wi-Fi.';
  }
  if (language == 'ar') {
    final message = error.toString();
    if (message.contains('إذن')) return message.replaceFirst('Bad state: ', '');
    return 'تعذّر إكمال العملية. حاول مجددًا.';
  }
  return error.toString();
}
