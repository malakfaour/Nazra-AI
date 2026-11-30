import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:nazra/main.dart';
import 'package:nazra/services/nazra_api.dart';

class _HangingApi extends NazraApi {
  _HangingApi() : super('http://example.test');
  final pending = Completer<HealthResult>();

  @override
  Future<HealthResult> health({Duration timeout = const Duration(seconds: 12)}) => pending.future;
}

class _MemoryApi extends NazraApi {
  _MemoryApi(this.load, {String baseUrl = 'http://example.test'}) : super(baseUrl);
  final Future<MemorySummary> Function() load;

  @override
  Future<MemorySummary> memorySummary() => load();
}

Dio _respondingDio(Object? data) {
  final dio = Dio();
  dio.interceptors.add(InterceptorsWrapper(onRequest: (options, handler) {
    expect(options.path, 'http://example.test/health');
    handler.resolve(Response(requestOptions: options, data: data, statusCode: 200));
  }));
  return dio;
}

void main() {
  test('health accepts only the Nazra backend status and mock fields', () async {
    final result = await NazraApi('http://example.test/',
      dio: _respondingDio({'status': 'ok', 'mock': false})).health();
    expect(result.mock, isFalse);
    for (final payload in [
      {'status': 'down', 'mock': false},
      {'status': 'ok'},
      {'status': 'ok', 'mock': 'false'},
      {'detail': 'Not Found'},
    ]) {
      await expectLater(NazraApi('http://example.test', dio: _respondingDio(payload)).health(),
        throwsA(isA<InvalidHealthResponse>()));
    }
  });

  test('health check has an overall timeout even if a transport hangs', () async {
    final pending = Completer<void>();
    final dio = Dio();
    dio.interceptors.add(InterceptorsWrapper(onRequest: (options, handler) async {
      await pending.future;
      handler.resolve(Response(requestOptions: options, data: {'status': 'ok', 'mock': false}));
    }));
    await expectLater(NazraApi('http://example.test', dio: dio)
      .health(timeout: const Duration(milliseconds: 20)), throwsA(isA<TimeoutException>()));
    pending.complete();
    expect(readableError(TimeoutException('late')), contains('timed out'));
  });

  test('unreachable backend and wrong service return actionable errors', () async {
    final dio = Dio();
    dio.interceptors.add(InterceptorsWrapper(onRequest: (options, handler) {
      handler.reject(DioException(requestOptions: options,
        type: DioExceptionType.connectionError, message: 'Connection refused'));
    }));
    await expectLater(NazraApi('http://example.test', dio: dio).health(),
      throwsA(isA<DioException>()));
    final request = RequestOptions(path: 'http://example.test/health');
    final wrongService = DioException(requestOptions: request,
      response: Response(requestOptions: request, statusCode: 404),
      type: DioExceptionType.badResponse);
    expect(readableError(wrongService), contains('No /health route'));
    expect(readableError(wrongService, 'ar'), contains('/health'));
  });

  test('memory summary requires a valid backend proxy response', () async {
    Dio proxy(Object? data) {
      final dio = Dio();
      dio.interceptors.add(InterceptorsWrapper(onRequest: (options, handler) {
        expect(options.path, 'http://example.test/memory/summary');
        handler.resolve(Response(requestOptions: options, data: data, statusCode: 200));
      }));
      return dio;
    }

    final good = await NazraApi('http://example.test', dio: proxy({
      'vision_online': true, 'frames_recent': 5, 'questions_today': 1,
    })).memorySummary();
    expect(good.visionOnline, isTrue);
    expect(good.framesRecent, 5);
    await expectLater(NazraApi('http://example.test', dio: proxy({'detail': 'Not Found'}))
      .memorySummary(), throwsA(isA<InvalidMemorySummaryResponse>()));
  });

  testWidgets('Settings connection check leaves Connecting after a hung request', (tester) async {
    final settings = AppSettings()..apiUrl = 'http://example.test';
    await tester.pumpWidget(MaterialApp(home: SettingsScreen(settings: settings, api: _HangingApi())));
    await tester.scrollUntilVisible(find.text('Check connection'), 200,
      scrollable: find.byType(Scrollable).first);
    await tester.tap(find.text('Check connection'));
    await tester.pump();
    expect(find.text('Connecting'), findsOneWidget);
    await tester.pump(const Duration(seconds: 15));
    await tester.pump();
    expect(find.textContaining('timed out'), findsOneWidget);
    expect(find.text('Connecting'), findsNothing);
  });

  testWidgets('editing the backend URL invalidates a pending check', (tester) async {
    final settings = AppSettings()..apiUrl = 'http://example.test';
    await tester.pumpWidget(MaterialApp(home: SettingsScreen(settings: settings, api: _HangingApi())));
    await tester.scrollUntilVisible(find.text('Check connection'), 200,
      scrollable: find.byType(Scrollable).first);
    await tester.tap(find.text('Check connection'));
    await tester.pump();
    await tester.enterText(find.widgetWithText(TextField, 'Backend URL'), 'http://other.test:8000');
    await tester.pump(const Duration(seconds: 15));
    await tester.pump();
    expect(find.text('Backend address changed. Check connection again.'), findsOneWidget);
    expect(find.text('Connecting'), findsNothing);
  });

  testWidgets('home connection status leaves Connecting after a hung request', (tester) async {
    final settings = AppSettings()..apiUrl = 'http://example.test';
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: ConnectionStatus(settings: settings, api: _HangingApi()))));
    await tester.pump();
    expect(find.text('Connecting'), findsOneWidget);
    await tester.pump(const Duration(seconds: 15));
    await tester.pump();
    expect(find.textContaining('timed out'), findsOneWidget);
    expect(find.text('Connecting'), findsNothing);
  });

  testWidgets('memory card distinguishes backend failure from vision offline', (tester) async {
    final settings = AppSettings();
    final backendFailure = _MemoryApi(() async => throw DioException(
      requestOptions: RequestOptions(path: '/memory/summary'),
      type: DioExceptionType.connectionError));
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: MemoryCard(key: const ValueKey('backend'), settings: settings, api: backendFailure, onOpen: () {}))));
    await tester.pump();
    expect(find.textContaining('Could not check visual memory'), findsOneWidget);
    expect(find.textContaining('Visual memory is offline'), findsNothing);

    final visionOffline = _MemoryApi(() async => const MemorySummary(
      visionOnline: false, framesRecent: 0));
    await tester.pumpWidget(MaterialApp(home: Scaffold(
      body: MemoryCard(key: const ValueKey('vision'), settings: settings, api: visionOffline, onOpen: () {}))));
    await tester.pump();
    expect(find.textContaining('Visual memory is offline'), findsOneWidget);
  });

  testWidgets('memory card refreshes for a changed backend and ignores the old response', (tester) async {
    final settings = AppSettings();
    final oldResponse = Completer<MemorySummary>();
    final oldApi = _MemoryApi(() => oldResponse.future, baseUrl: 'http://old.test:8000');
    final newApi = _MemoryApi(() async => const MemorySummary(
      visionOnline: true, framesRecent: 7), baseUrl: 'http://new.test:8000');
    Widget card(NazraApi api) => MaterialApp(home: Scaffold(
      body: MemoryCard(settings: settings, api: api, onOpen: () {})));

    await tester.pumpWidget(card(oldApi));
    await tester.pumpWidget(card(newApi));
    await tester.pump();
    expect(find.text('7'), findsOneWidget);
    oldResponse.complete(const MemorySummary(visionOnline: false, framesRecent: 1));
    await tester.pump();
    expect(find.text('7'), findsOneWidget);
    expect(find.textContaining('Visual memory is offline'), findsNothing);
  });
}
