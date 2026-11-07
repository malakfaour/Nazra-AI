import 'package:dio/dio.dart';

class AskResult {
  const AskResult({required this.transcript, required this.answer, required this.language, required this.confidence});
  final String transcript;
  final String answer;
  final String language;
  final double confidence;

  factory AskResult.fromJson(Map<String, dynamic> json) => AskResult(
    transcript: json['transcript'] as String,
    answer: json['answer'] as String,
    language: json['language'] as String,
    confidence: (json['confidence'] as num).toDouble(),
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

class NazraApi {
  NazraApi(String baseUrl, {Dio? dio}) : _dio = dio ?? Dio(), baseUrl = baseUrl.replaceAll(RegExp(r'/$'), '');
  final Dio _dio;
  final String baseUrl;

  Options get _options => Options(sendTimeout: const Duration(seconds: 30), receiveTimeout: const Duration(seconds: 60));

  Future<HealthResult> health() async {
    final response = await _dio.get<Map<String, dynamic>>('$baseUrl/health', options: _options);
    return HealthResult(mock: response.data!['mock'] as bool);
  }

  Future<AskResult> ask(String audioPath, String language) async {
    final body = FormData.fromMap({
      'audio': await MultipartFile.fromFile(audioPath, filename: 'question.wav', contentType: DioMediaType('audio', 'wav')),
      'language': language,
    });
    final response = await _dio.post<Map<String, dynamic>>('$baseUrl/ask', data: body, options: _options);
    return AskResult.fromJson(response.data!);
  }

  Future<List<QaItem>> history() async {
    final response = await _dio.get<List<dynamic>>('$baseUrl/qa-history', options: _options);
    return response.data!.map((item) => QaItem.fromJson(item as Map<String, dynamic>)).toList();
  }
}

String readableError(Object error) {
  if (error is DioException) {
    final status = error.response?.statusCode;
    if (status != null) return 'Server returned HTTP $status.';
    return 'Could not reach the server. Check the address and network.';
  }
  return error.toString();
}
