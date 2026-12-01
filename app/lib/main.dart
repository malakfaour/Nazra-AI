import 'dart:async';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter/services.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'services/device_voice.dart';
import 'services/live_events.dart';
import 'services/nazra_api.dart';
import 'services/voice_controller.dart';
import 'services/whip_publisher.dart';
import 'services/speech_service.dart';
import 'services/voice_commands.dart';
import 'camera_modes_screen.dart';
import 'ui/face_guard.dart';
import 'ui/nazra_design.dart';
import 'ui/nazra_widgets.dart';

void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final settings = AppSettings();
  await settings.load();
  runApp(NazraApp(settings: settings));
}

enum FeedbackKind { success, recordingStart, recordingStop, capture, error }

class AppSettings extends ChangeNotifier {
  String language = 'en';
  String apiUrl = '';
  String whipUrl = '';
  bool speakAnswers = true;
  double speechRate = 0.5;
  bool highContrast = false;
  bool voiceCommands = false;
  bool vibration = true;
  bool spokenStatus = true;
  bool largeControls = true;
  double textScale = 1.0;
  Future<void> load() async {
    final p = await SharedPreferences.getInstance();
    language = p.getString('language') ?? language;
    apiUrl = p.getString('apiUrl') ?? apiUrl;
    whipUrl = p.getString('whipUrl') ?? whipUrl;
    speakAnswers = p.getBool('speakAnswers') ?? speakAnswers;
    speechRate = p.getDouble('speechRate') ?? speechRate;
    highContrast = p.getBool('highContrast') ?? highContrast;
    voiceCommands = p.getBool('voiceCommands') ?? voiceCommands;
    vibration = p.getBool('vibration') ?? vibration;
    spokenStatus = p.getBool('spokenStatus') ?? spokenStatus;
    largeControls = p.getBool('largeControls') ?? largeControls;
    textScale = p.getDouble('textScale') ?? textScale;
    SpeechService.instance.serverUrl = apiUrl;
    notifyListeners();
  }
  Future<void> save() async {
    final p = await SharedPreferences.getInstance();
    await p.setString('language', language);
    await p.setString('apiUrl', apiUrl);
    await p.setString('whipUrl', whipUrl);
    await p.setBool('speakAnswers', speakAnswers);
    await p.setDouble('speechRate', speechRate);
    await p.setBool('highContrast', highContrast);
    await p.setBool('voiceCommands', voiceCommands);
    await p.setBool('vibration', vibration);
    await p.setBool('spokenStatus', spokenStatus);
    await p.setBool('largeControls', largeControls);
    await p.setDouble('textScale', textScale);
    SpeechService.instance.serverUrl = apiUrl;
    notifyListeners();
  }
  String t(String key) => labels[key]?[language] ?? key;
  Future<void> feedback({FeedbackKind kind = FeedbackKind.success, bool error = false}) async {
    if (!vibration) return;
    if (error || kind == FeedbackKind.error) { await HapticFeedback.vibrate(); }
    else if (kind == FeedbackKind.recordingStart) { await HapticFeedback.lightImpact(); }
    else if (kind == FeedbackKind.recordingStop) { await HapticFeedback.mediumImpact(); }
    else if (kind == FeedbackKind.capture) { await HapticFeedback.heavyImpact(); }
    else { await HapticFeedback.selectionClick(); }
  }
}

const labels = <String, Map<String, String>>{
  'home': {'en':'Home','ar':'الرئيسية'},
  'hello': {'en':'Hello! 👋','ar':'مرحباً! 👋'},
  'howHelp': {'en':'How can I help you today?','ar':'كيف يمكنني مساعدتك اليوم؟'},
  'cameraSubtitle': {'en':'Describe what is around you','ar':'صِف ما يحيط بك'},
  'askSubtitle': {'en':'Ask a question using your voice','ar':'اطرح سؤالاً بصوتك'},
  'pastSubtitle': {'en':'What did I see earlier?','ar':'ماذا رأيت سابقاً؟'},
  'tagline': {'en':'See through sound.','ar':'انظر عبر الصوت.'},
  'getStarted': {'en':'Get started','ar':'ابدأ الآن'},
  'playAnswer': {'en':'Play answer','ar':'استمع للإجابة'},
  'followUp': {'en':'Ask a follow-up question','ar':'اسأل سؤالاً آخر'},
  'textSize': {'en':'Text size','ar':'حجم النص'},
  'highContrast': {'en':'High contrast','ar':'تباين عالٍ'},
  'startCamera': {'en':'Start camera','ar':'ابدأ الكاميرا'},
  'ask': {'en':'Ask Nazra','ar':'اسأل نظرة'},
  'history': {'en':'Recent answers','ar':'الإجابات الأخيرة'},
  'settings': {'en':'Settings','ar':'الإعدادات'},
  'camera': {'en':'Camera','ar':'الكاميرا'},
  'startStream': {'en':'Start streaming','ar':'ابدأ البث'},
  'stopStream': {'en':'Stop streaming','ar':'أوقف البث'},
  'idle': {'en':'Camera off','ar':'الكاميرا متوقفة'},
  'connecting': {'en':'Connecting','ar':'جارٍ الاتصال'},
  'connected': {'en':'Streaming live','ar':'البث مباشر'},
  'failed': {'en':'Connection failed. Retry.','ar':'فشل الاتصال. أعد المحاولة.'},
  'iceFailed': {'en':'Camera reached the WHIP server, but the media connection failed. Check that MediaMTX advertises a reachable address and UDP port 8189 is open.','ar':'وصلت الكاميرا إلى خادم WHIP، لكن اتصال الفيديو فشل. تحقق من أن MediaMTX يعلن عنواناً يمكن الوصول إليه وأن منفذ UDP 8189 مفتوح.'},
  'record': {'en':'Start recording','ar':'ابدأ التسجيل'},
  'recordHint': {'en':'Hold to talk and release to send, or tap to start and stop.','ar':'اضغط مطولاً للتحدث ثم ارفع إصبعك للإرسال، أو اضغط للبدء والإيقاف.'},
  'stopRecord': {'en':'Stop and send','ar':'أوقف وأرسل'},
  'cancel': {'en':'Cancel recording','ar':'ألغِ التسجيل'},
  'processing': {'en':'Processing your question','ar':'جارٍ معالجة سؤالك'},
  'question': {'en':'Question','ar':'السؤال'},
  'answer': {'en':'Answer','ar':'الإجابة'},
  'warning': {'en':'AI answers may be uncertain. Keep using your usual mobility aids.','ar':'قد تكون إجابات الذكاء الاصطناعي غير مؤكدة. واصل استخدام وسائل التنقل المعتادة.'},
  'serverHistory': {'en':'Saved on this server until the retention period ends.','ar':'محفوظة على هذا الخادم حتى انتهاء مدة الاحتفاظ.'},
  'listeningProcessing': {'en':'Processing voice command','ar':'جارٍ معالجة الأمر الصوتي'},
  'voiceRecognized': {'en':'Voice command recognized','ar':'تم التعرف على الأمر الصوتي'},
  'voiceExecuting': {'en':'Executing voice command','ar':'جارٍ تنفيذ الأمر الصوتي'},
  'voiceUnrecognized': {'en':'Command not understood. Please try again.','ar':'لم أفهم الأمر. حاول مجددًا.'},
  'empty': {'en':'No questions yet.','ar':'لا توجد أسئلة بعد.'},
  'language': {'en':'Language','ar':'اللغة'},
  'speak': {'en':'Speak answers','ar':'اقرأ الإجابات صوتياً'},
  'rate': {'en':'Speech rate','ar':'سرعة الكلام'},
  'apiUrl': {'en':'Backend URL','ar':'عنوان الخادم'},
  'whipUrl': {'en':'WHIP URL','ar':'عنوان بث WHIP'},
  'check': {'en':'Check connection','ar':'تحقق من الاتصال'},
  'save': {'en':'Save settings','ar':'احفظ الإعدادات'},
  'refresh': {'en':'Refresh','ar':'تحديث'},
  'configureServer': {'en':'Open Settings and enter the backend address of your computer.','ar':'افتح الإعدادات وأدخل عنوان خادم الكمبيوتر.'},
  'configureCamera': {'en':'Open Settings and enter the WHIP address of your computer.','ar':'افتح الإعدادات وأدخل عنوان بث WHIP للكمبيوتر.'},
  'phoneAddress': {'en':'On a phone, use the computer’s reachable LAN IP. 10.0.2.2 works only in an Android emulator.','ar':'على الهاتف، استخدم عنوان الشبكة المحلية للكمبيوتر. العنوان 10.0.2.2 مخصص لمحاكي أندرويد فقط.'},
  'captureMode': {'en':'Capture & Answer','ar':'التقط واسأل'},
  'captureSubtitle': {'en':'Take one photo and hear a description','ar':'التقط صورة واحدة واستمع إلى وصفها'},
  'liveMode': {'en':'Live Description','ar':'الوصف المباشر'},
  'liveSubtitle': {'en':'Hear descriptions when the view changes','ar':'استمع إلى وصف عند تغيّر المشهد'},
  'capture': {'en':'Capture','ar':'التقط صورة'},
  'captureAgain': {'en':'Capture again','ar':'التقط صورة أخرى'},
  'askImage': {'en':'Ask about this image','ar':'اسأل عن هذه الصورة'},
  'startLive': {'en':'Start live description','ar':'ابدأ الوصف المباشر'},
  'pauseLive': {'en':'Pause','ar':'إيقاف مؤقت'},
  'resumeLive': {'en':'Resume','ar':'استئناف'},
  'stopLive': {'en':'Stop live description','ar':'أوقف الوصف المباشر'},
  'paused': {'en':'Paused','ar':'متوقف مؤقتًا'},
  'speaking': {'en':'Speaking','ar':'يتحدث'},
  'audioIdle': {'en':'Audio ready','ar':'الصوت جاهز'},
  'waitingFrame': {'en':'Waiting for a fresh camera frame','ar':'بانتظار صورة حديثة من الكاميرا'},
  'cameraPermission': {'en':'Camera permission is required. Enable it in Android settings.','ar':'إذن الكاميرا مطلوب. فعّله من إعدادات أندرويد.'},
  'speechFailed': {'en':'Could not play speech. You can read or replay the answer.','ar':'تعذّر تشغيل الصوت. يمكنك قراءة الإجابة أو إعادة تشغيلها.'},
  'surroundings': {'en':'Describe My Surroundings','ar':'صف ما حولي'},
  'surroundingsHint': {'en':'Open the camera and describe what is visible','ar':'افتح الكاميرا واستمع إلى وصف ما يظهر'},
  'readText': {'en':'Read Text','ar':'اقرأ النص'},
  'readTextHint': {'en':'Capture a page or sign and hear its words','ar':'التقط صفحة أو لافتة واستمع إلى نصها'},
  'memory': {'en':'Visual Memory','ar':'الذاكرة البصرية'},
  'memoryHint': {'en':'Ask about what the camera saw earlier','ar':'اسأل عمّا رأته الكاميرا سابقًا'},
  'objectName': {'en':'Object to find','ar':'الشيء المطلوب'},
  'scanAgain': {'en':'Scan again','ar':'ابحث مرة أخرى'},
  'listenOn': {'en':'Voice commands on. Listening for Nazra.','ar':'الأوامر الصوتية تعمل. أستمع لكلمة نظرة.'},
  'listenOff': {'en':'Voice commands off','ar':'الأوامر الصوتية متوقفة'},
  'listeningNow': {'en':'Listening for Nazra','ar':'أستمع لكلمة نظرة'},
  'listeningWaiting': {'en':'Voice commands on. Waiting to listen.','ar':'الأوامر الصوتية تعمل. بانتظار الاستماع.'},
  'enableVoice': {'en':'Enable voice commands','ar':'فعّل الأوامر الصوتية'},
  'disableVoice': {'en':'Disable voice commands','ar':'أوقف الأوامر الصوتية'},
  'vibration': {'en':'Vibration feedback','ar':'الاهتزاز عند الإجراءات'},
  'spokenStatus': {'en':'Speak important status changes','ar':'انطق التغييرات المهمة'},
  'largeControls': {'en':'Large controls','ar':'أزرار كبيرة'},
  'slow': {'en':'Slow','ar':'بطيء'},
  'normal': {'en':'Normal','ar':'عادي'},
  'fast': {'en':'Fast','ar':'سريع'},
  'voiceSection': {'en':'Voice and language','ar':'الصوت واللغة'},
  'accessSection': {'en':'Accessibility','ar':'إمكانية الوصول'},
  'connectionSection': {'en':'Connection','ar':'الاتصال'},
  'stopSpeaking': {'en':'Stop speaking','ar':'أوقف الكلام'},
  'pauseSpeech': {'en':'Pause speech','ar':'أوقف الكلام مؤقتًا'},
  'resumeSpeech': {'en':'Resume speech','ar':'أكمل الكلام'},
  'retry': {'en':'Retry','ar':'أعد المحاولة'},
  'cameraReady': {'en':'Camera ready.','ar':'الكاميرا جاهزة.'},
  'analyzingImage': {'en':'Analyzing image.','ar':'أحلّل الصورة.'},
  'readingText': {'en':'Reading text.','ar':'أقرأ النص.'},
  'recordingStarted': {'en':'Recording started.','ar':'بدأ التسجيل.'},
  'recordingStopped': {'en':'Recording stopped.','ar':'توقف التسجيل.'},
  'liveStarted': {'en':'Live description started.','ar':'بدأ الوصف المباشر.'},
  'livePaused': {'en':'Live description paused.','ar':'توقف الوصف المباشر مؤقتًا.'},
  'connectionLost': {'en':'Connection lost. Trying to reconnect.','ar':'انقطع الاتصال. جارٍ إعادة الاتصال.'},
  'connectedReady': {'en':'Connected. Nazra-AI is ready.','ar':'تم استعادة الاتصال. نظرة جاهزة.'},
  'memoryCard': {'en':'What Nazra remembers','ar':'ما تتذكره نظرة'},
  'momentsRecent': {'en':'moments remembered','ar':'لحظة محفوظة'},
  'questionsToday': {'en':'questions today','ar':'سؤال اليوم'},
  'seenRecently': {'en':'Seen in the last 30 minutes','ar':'شوهد خلال آخر 30 دقيقة'},
  'visionOffline': {'en':'Visual memory is offline. Check that the vision service is running.','ar':'الذاكرة البصرية غير متصلة. تأكد من تشغيل خدمة الرؤية.'},
  'memoryStatusUnavailable': {'en':'Could not check visual memory through the backend. Check its address and connection.','ar':'تعذّر فحص الذاكرة البصرية عبر الخادم. تحقق من عنوانه والاتصال.'},
  'memoryRouteMissing': {'en':'The backend has no /memory/summary route. Check that the phone reaches the Nazra backend on port 8000.','ar':'صفحة /memory/summary غير موجودة. تأكد من وصول الهاتف إلى خادم نظرة على المنفذ 8000.'},
  'addressChanged': {'en':'Backend address changed. Check connection again.','ar':'تغيّر عنوان الخادم. تحقق من الاتصال مجددًا.'},
  'noMemory': {'en':'Nothing remembered yet. Start streaming so Nazra can remember.','ar':'لا شيء محفوظ بعد. ابدأ البث لكي تتذكر نظرة.'},
  'online': {'en':'Online','ar':'متصل'},
  'offline': {'en':'Offline','ar':'غير متصل'},
  'stageTranscribing': {'en':'Listening','ar':'الاستماع'},
  'stageSearching': {'en':'Searching memory','ar':'البحث في الذاكرة'},
  'stageAnswering': {'en':'Answering','ar':'الإجابة'},
  'heard': {'en':'I heard','ar':'سمعت'},
  'lookedAt': {'en':'What Nazra looked at','ar':'ما نظرت إليه نظرة'},
  'confidence': {'en':'Confidence','ar':'الثقة'},
  'privacyNote': {'en':'Faces are blurred before any image is saved.','ar':'تُموَّه الوجوه قبل حفظ أي صورة.'},
  'cameraUnavailable': {'en':'Camera stream unavailable. Please check the connection.','ar':'بث الكاميرا غير متاح. تحقق من الاتصال.'},
};

final appNavigatorKey = GlobalKey<NavigatorState>();
String historyTimestamp(DateTime timestamp) {
  final local = timestamp.toLocal();
  String two(int value) => value.toString().padLeft(2, '0');
  return '${local.year}-${two(local.month)}-${two(local.day)} ${two(local.hour)}:${two(local.minute)}';
}
Future<void> Function(ParsedCommand)? activeLiveCommand;
bool Function()? activeLiveIsPaused;

Future<void> handleVoiceCommand(AppSettings settings, ParsedCommand command, String audioPath) async {
  final navigator = appNavigatorKey.currentState;
  if (navigator == null) {
    voiceDebug('action skipped: navigator unavailable intent=${command.intent.name}');
    throw StateError('Navigation is not ready. Please try the command again.');
  }
  voiceDebug('action starting intent=${command.intent.name}');
  switch (command.intent) {
    case VoiceIntent.repeat:
      await SpeechService.instance.repeat();
    case VoiceIntent.stopSpeaking:
      await SpeechService.instance.stop();
    case VoiceIntent.pause:
      if (activeLiveCommand != null) { await activeLiveCommand!(command); }
      else { await SpeechService.instance.pause(); }
    case VoiceIntent.resume:
      if (activeLiveCommand != null) { await activeLiveCommand!(command); }
      else { await SpeechService.instance.resume(); }
    case VoiceIntent.stopLive:
      if (activeLiveCommand != null) { await activeLiveCommand!(command); }
      else { await SpeechService.instance.stop(); }
    case VoiceIntent.startLive:
      if (activeLiveCommand != null) { await activeLiveCommand!(command); break; }
      navigator.push(MaterialPageRoute(builder: (_) => LiveDescriptionScreen(settings: settings, autoStart: true)));
    case VoiceIntent.ask:
      if (activeLiveCommand != null) { await activeLiveCommand!(command); break; }
      navigator.push(MaterialPageRoute(builder: (_) => VoiceScreen(settings: settings)));
    case VoiceIntent.describe:
    case VoiceIntent.readText:
      if (activeLiveCommand != null) { await activeLiveCommand!(command); break; }
      navigator.push(MaterialPageRoute(builder: (_) => CaptureAnswerScreen(settings: settings,
        initialTask: command.intent == VoiceIntent.readText ? 'read_text' : 'describe',
        autoCapture: true)));
    case VoiceIntent.memory:
      final shouldResume = activeLiveCommand != null && activeLiveIsPaused?.call() == false;
      if (shouldResume) await activeLiveCommand!(const ParsedCommand(VoiceIntent.pause));
      try {
        final result = await NazraApi(settings.apiUrl).ask(audioPath, settings.language);
        navigator.push(MaterialPageRoute(builder: (_) => CommandAnswerScreen(settings: settings, answer: result.answer)));
        if (settings.speakAnswers) await SpeechService.instance.speak(result.answer, result.language, settings.speechRate);
      } catch (_) {
        await settings.feedback(error: true);
      } finally {
        if (shouldResume && activeLiveCommand != null) {
          await activeLiveCommand!(const ParsedCommand(VoiceIntent.resume));
        }
      }
    case VoiceIntent.openCamera:
      navigator.push(MaterialPageRoute(builder: (_) => CameraModesScreen(settings: settings)));
    case VoiceIntent.openMemory:
      navigator.push(MaterialPageRoute(builder: (_) => HistoryScreen(settings: settings)));
    case VoiceIntent.home:
      navigator.popUntil((route) => route.isFirst);
  }
  voiceDebug('action completed intent=${command.intent.name}');
}

class CommandAnswerScreen extends StatelessWidget {
  const CommandAnswerScreen({super.key, required this.settings, required this.answer});
  final AppSettings settings;
  final String answer;
  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(title: Text(settings.t('answer'))),
    body: SafeArea(child: ListView(padding: const EdgeInsets.all(24), children: [
      Semantics(liveRegion: true, child: Text(answer, style: const TextStyle(fontSize: 25))),
      const SizedBox(height: 20),
      FilledButton(onPressed: SpeechService.instance.repeat, child: Text(settings.t('playAnswer'))),
      OutlinedButton(onPressed: () => Navigator.popUntil(context, (route) => route.isFirst),
        child: Text(settings.t('home'))),
    ])));
}

class SpeechControls extends StatelessWidget {
  const SpeechControls({super.key, required this.settings});
  final AppSettings settings;
  @override
  Widget build(BuildContext context) => AnimatedBuilder(animation: SpeechService.instance,
    builder: (context, _) => Column(children: [
      Semantics(liveRegion: true, child: Text(SpeechService.instance.speaking
        ? settings.t('speaking') : settings.t('audioIdle'))),
      const SizedBox(height: 8),
      Wrap(spacing: 10, runSpacing: 10, alignment: WrapAlignment.center, children: [
        OutlinedButton(onPressed: SpeechService.instance.lastAnswer == null ? null : SpeechService.instance.repeat,
          child: Text(settings.t('playAnswer'))),
        OutlinedButton(onPressed: SpeechService.instance.speaking ? SpeechService.instance.pause : null,
          child: Text(settings.t('pauseSpeech'))),
        OutlinedButton(onPressed: SpeechService.instance.stop, child: Text(settings.t('stopSpeaking'))),
      ]),
    ]));
}

class ConnectionStatus extends StatefulWidget {
  const ConnectionStatus({super.key, required this.settings, this.onDark = false, this.api});
  final AppSettings settings;
  final bool onDark;
  final NazraApi? api;
  @override
  State<ConnectionStatus> createState() => _ConnectionStatusState();
}

class _ConnectionStatusState extends State<ConnectionStatus> {
  Timer? timer;
  bool checking = false;
  bool? connected;
  String? checkedUrl;
  String? connectionError;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) { if (mounted) unawaited(_check()); });
    timer = Timer.periodic(const Duration(seconds: 30), (_) => unawaited(_check()));
  }
  @override
  void didUpdateWidget(ConnectionStatus oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (checkedUrl != widget.settings.apiUrl) {
      connected = null;
      connectionError = null;
      WidgetsBinding.instance.addPostFrameCallback((_) { if (mounted) unawaited(_check()); });
    }
  }
  Future<void> _check() async {
    final url = widget.settings.apiUrl;
    if (checking || url.isEmpty) return;
    checking = true;
    checkedUrl = url;
    try {
      await (widget.api ?? NazraApi(url)).health().timeout(const Duration(seconds: 15));
      if (!mounted || url != widget.settings.apiUrl) return;
      final wasConnected = connected;
      setState(() { connected = true; connectionError = null; });
      if (wasConnected == false && widget.settings.spokenStatus && !SpeechService.instance.speaking) {
        await SpeechService.instance.speak(widget.settings.t('connectedReady'),
          widget.settings.language, widget.settings.speechRate, automatic: true, remember: false);
      }
    } catch (error) {
      if (!mounted || url != widget.settings.apiUrl) return;
      final wasConnected = connected;
      setState(() { connected = false; connectionError = readableError(error, widget.settings.language); });
      if (wasConnected == true && widget.settings.spokenStatus && !SpeechService.instance.speaking) {
        await SpeechService.instance.speak(widget.settings.t('connectionLost'),
          widget.settings.language, widget.settings.speechRate, automatic: true, remember: false);
      }
    } finally {
      checking = false;
      if (mounted && url != widget.settings.apiUrl) unawaited(_check());
    }
  }
  @override
  void dispose() { timer?.cancel(); super.dispose(); }
  @override
  Widget build(BuildContext context) {
    final s = widget.settings;
    if (s.apiUrl.isEmpty) {
      return Text(s.t('configureServer'), style: widget.onDark ? const TextStyle(color: Colors.white) : null);
    }
    final label = connected == null ? s.t('connecting') : connected! ? s.t('connectedReady') : s.t('failed');
    final color = connected == null ? const Color(0xFFD97706)
        : connected! ? const Color(0xFF22C55E) : const Color(0xFFEF4444);
    return Semantics(liveRegion: true, child: Column(crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min, children: [
        Row(mainAxisSize: MainAxisSize.min, children: [
          Flexible(child: NazraPill(label: label, color: color, onDark: widget.onDark)),
          if (connected == false) TextButton(onPressed: checking ? null : _check,
            style: widget.onDark ? TextButton.styleFrom(foregroundColor: Colors.white) : null,
            child: Text(s.t('retry'))),
        ]),
        if (connected == false && connectionError != null) Text(connectionError!,
          style: TextStyle(color: widget.onDark ? Colors.white : Theme.of(context).colorScheme.error)),
      ]));
  }
}

class NazraApp extends StatefulWidget {
  const NazraApp({super.key, required this.settings});
  final AppSettings settings;
  @override
  State<NazraApp> createState() => _NazraAppState();
}

class _NazraAppState extends State<NazraApp> with WidgetsBindingObserver {
  bool _lifecycleSuspended = false;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    HandsFreeController.instance.configure(backend: widget.settings.apiUrl, locale: widget.settings.language);
    HandsFreeController.instance.onCommand = (command, audio) => handleVoiceCommand(widget.settings, command, audio);
    HandsFreeController.instance.onPermissionDenied = () {
      widget.settings.voiceCommands = false;
      unawaited(widget.settings.save());
    };
    if (widget.settings.voiceCommands) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) unawaited(HandsFreeController.instance.enable());
      });
    }
  }
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      if (_lifecycleSuspended) {
        _lifecycleSuspended = false;
        HandsFreeController.instance.resume();
      }
    } else if (!_lifecycleSuspended) {
      _lifecycleSuspended = true;
      HandsFreeController.instance.suspend();
      unawaited(SpeechService.instance.stop());
    }
  }
  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    HandsFreeController.instance.onCommand = null;
    HandsFreeController.instance.onPermissionDenied = null;
    unawaited(HandsFreeController.instance.disable());
    super.dispose();
  }
  @override
  Widget build(BuildContext context) => AnimatedBuilder(animation: widget.settings, builder: (context, _) {
    final settings = widget.settings;
    HandsFreeController.instance.configure(backend: settings.apiUrl, locale: settings.language);
    return MaterialApp(
    navigatorKey: appNavigatorKey,
    title: 'Nazra AI', debugShowCheckedModeBanner: false,
    locale: Locale(settings.language),
    supportedLocales: const [Locale('en'), Locale('ar')],
    localizationsDelegates: const [GlobalMaterialLocalizations.delegate, GlobalWidgetsLocalizations.delegate, GlobalCupertinoLocalizations.delegate],
    builder: (context, child) => Directionality(textDirection: settings.language == 'ar' ? TextDirection.rtl : TextDirection.ltr,
      child: MediaQuery(data: MediaQuery.of(context).copyWith(
        textScaler: TextScaler.linear(MediaQuery.textScalerOf(context).scale(1) * settings.textScale)), child: child!)),
    theme: ThemeData(useMaterial3: true,
      scaffoldBackgroundColor: settings.highContrast ? Colors.white : NazraColors.canvas,
      colorScheme: ColorScheme.fromSeed(seedColor: NazraColors.violet, primary: NazraColors.violet,
        surface: settings.highContrast ? Colors.white : NazraColors.canvas),
      textTheme: const TextTheme(bodyLarge: TextStyle(fontSize: 18), titleLarge: TextStyle(fontSize: 25, fontWeight: FontWeight.bold)),
      appBarTheme: const AppBarTheme(backgroundColor: Colors.transparent, surfaceTintColor: Colors.transparent,
        scrolledUnderElevation: 0, centerTitle: true, foregroundColor: NazraColors.ink,
        titleTextStyle: TextStyle(color: NazraColors.ink, fontSize: 21, fontWeight: FontWeight.w800)),
      filledButtonTheme: FilledButtonThemeData(style: FilledButton.styleFrom(
        minimumSize: Size.fromHeight(settings.largeControls ? 72 : 56),
        backgroundColor: NazraColors.violet, foregroundColor: Colors.white,
        textStyle: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(22)))),
      outlinedButtonTheme: OutlinedButtonThemeData(style: OutlinedButton.styleFrom(
        minimumSize: Size.fromHeight(settings.largeControls ? 64 : 52),
        foregroundColor: NazraColors.violet, side: const BorderSide(color: NazraColors.violet, width: 1.5),
        textStyle: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(22)))),
      inputDecorationTheme: InputDecorationTheme(filled: true, fillColor: Colors.white,
        border: OutlineInputBorder(borderRadius: BorderRadius.circular(18), borderSide: const BorderSide(color: NazraColors.lilac)),
        enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(18), borderSide: const BorderSide(color: NazraColors.lilac)),
        focusedBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(18), borderSide: const BorderSide(color: NazraColors.violet, width: 2))),
      snackBarTheme: const SnackBarThemeData(behavior: SnackBarBehavior.floating)),
    home: SplashScreen(settings: settings),
  );
  });
}

class SplashScreen extends StatefulWidget {
  const SplashScreen({super.key, required this.settings});
  final AppSettings settings;
  @override
  State<SplashScreen> createState() => _SplashScreenState();
}
class _SplashScreenState extends State<SplashScreen> {
  @override
  void initState() {
    super.initState();
    Future<void>.delayed(const Duration(milliseconds: 700), () {
      if (mounted) Navigator.pushReplacement(context, MaterialPageRoute(builder: (_) => HomeScreen(settings: widget.settings)));
    });
  }
  static Widget _glow(double size) => Container(width: size, height: size,
    decoration: BoxDecoration(shape: BoxShape.circle, color: Colors.white.withValues(alpha: .07)));
  @override
  Widget build(BuildContext context) => Scaffold(body: Container(
    decoration: const BoxDecoration(gradient: NazraGradients.hero),
    child: SafeArea(child: Stack(children: [
      Positioned(top: -70, right: -50, child: _glow(240)),
      Positioned(top: 190, left: -80, child: _glow(170)),
      const Align(alignment: Alignment.bottomCenter, child: NazraWave(height: 180)),
      Center(child: TweenAnimationBuilder<double>(
        tween: Tween(begin: 0, end: 1), duration: const Duration(milliseconds: 600), curve: Curves.easeOutCubic,
        builder: (context, v, child) => Opacity(opacity: v, child: Transform.scale(scale: .9 + .1 * v, child: child)),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Container(padding: const EdgeInsets.all(22),
            decoration: BoxDecoration(shape: BoxShape.circle, color: Colors.white.withValues(alpha: .1),
              border: Border.all(color: Colors.white.withValues(alpha: .25))),
            child: const NazraLogo(size: 84, color: Colors.white)),
          const SizedBox(height: 18),
          const Text('Nazra', style: TextStyle(color: Colors.white, fontSize: 48, fontWeight: FontWeight.w900, letterSpacing: 1)),
          const Text('نظرة', style: TextStyle(color: Colors.white70, fontSize: 30, fontWeight: FontWeight.bold)),
          const SizedBox(height: 18),
          Text(widget.settings.t('tagline'), style: const TextStyle(color: Colors.white, fontSize: 18)),
          const SizedBox(height: 14),
          NazraPill(label: widget.settings.t('privacyNote'), color: Colors.white, icon: Icons.shield_outlined, onDark: true),
        ]))),
      Positioned(left: 24, right: 24, bottom: 35, child: FilledButton(
        style: FilledButton.styleFrom(backgroundColor: Colors.white, foregroundColor: NazraColors.ink),
        onPressed: () => Navigator.pushReplacement(context, MaterialPageRoute(builder: (_) => HomeScreen(settings: widget.settings))),
        child: Text(widget.settings.t('getStarted')))),
    ])),
  ));
}
class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key, required this.settings});
  final AppSettings settings;

  void _open(BuildContext context, Widget screen) =>
    Navigator.push(context, MaterialPageRoute(builder: (_) => screen));

  @override
  Widget build(BuildContext context) {
    final api = settings.apiUrl.isEmpty ? null : NazraApi(settings.apiUrl);
    return Scaffold(
      appBar: AppBar(
        backgroundColor: _HomeHeader.top, foregroundColor: Colors.white, centerTitle: false,
        systemOverlayStyle: SystemUiOverlayStyle.light,
        title: const Row(mainAxisSize: MainAxisSize.min, children: [
          NazraLogo(size: 32, color: Colors.white), SizedBox(width: 8),
          Text('Nazra', style: TextStyle(color: Colors.white, fontSize: 22, fontWeight: FontWeight.w900)),
        ]),
        actions: [AnimatedBuilder(
          animation: HandsFreeController.instance, builder: (context, _) => IconButton(
          tooltip: settings.t(HandsFreeController.instance.enabled ? 'disableVoice' : 'enableVoice'),
          icon: Icon(HandsFreeController.instance.enabled ? Icons.mic : Icons.mic_off), onPressed: () async {
            settings.voiceCommands = !HandsFreeController.instance.enabled;
            if (settings.voiceCommands) { await HandsFreeController.instance.enable(); }
            else { await HandsFreeController.instance.disable(); }
            settings.voiceCommands = HandsFreeController.instance.enabled;
            await settings.save();
          })), IconButton(
          tooltip: settings.t('settings'), icon: const Icon(Icons.settings_outlined),
          onPressed: () => _open(context, SettingsScreen(settings: settings)))]),
      body: ListView(padding: EdgeInsets.only(bottom: 28 + MediaQuery.paddingOf(context).bottom), children: [
        _HomeHeader(settings: settings),
        Padding(padding: const EdgeInsets.fromLTRB(20, 20, 20, 0), child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (api != null) ...[
            MemoryCard(settings: settings, api: api,
              onOpen: () => _open(context, HistoryScreen(settings: settings))),
            const SizedBox(height: 18),
          ],
          NazraFeatureTile(icon: Icons.visibility_rounded, gradient: NazraGradients.describe,
            title: settings.t('surroundings'), description: settings.t('surroundingsHint'),
            onPressed: () => _open(context, LiveDescriptionScreen(settings: settings))),
          const SizedBox(height: 14),
          NazraFeatureTile(icon: Icons.document_scanner_rounded, gradient: NazraGradients.read,
            title: settings.t('readText'), description: settings.t('readTextHint'),
            onPressed: () => _open(context, CaptureAnswerScreen(settings: settings, initialTask: 'read_text'))),
          const SizedBox(height: 14),
          NazraFeatureTile(icon: Icons.mic_rounded, gradient: NazraGradients.ask,
            title: settings.t('ask'), description: settings.t('askSubtitle'),
            onPressed: () => _open(context, VoiceScreen(settings: settings))),
          const SizedBox(height: 14),
          NazraFeatureTile(icon: Icons.history_rounded, gradient: NazraGradients.live,
            title: settings.t('memory'), description: settings.t('memoryHint'),
            onPressed: () => _open(context, HistoryScreen(settings: settings))),
          const SizedBox(height: 20),
          NazraPanel(padding: const EdgeInsets.fromLTRB(6, 8, 6, 16), child: Column(children: [
            AnimatedBuilder(animation: HandsFreeController.instance, builder: (context, _) {
              final listener = HandsFreeController.instance;
              return Column(children: [Semantics(liveRegion: true, child: SwitchListTile(
                secondary: Icon(listener.enabled ? Icons.hearing_rounded : Icons.hearing_disabled_rounded, color: NazraColors.violet),
                title: Text(settings.t('enableVoice'), style: const TextStyle(fontWeight: FontWeight.w700)),
                subtitle: Text(listener.enabled ? settings.t(switch (listener.phase) {
                  VoiceCommandPhase.recording => 'listeningNow',
                  VoiceCommandPhase.processing => 'listeningProcessing',
                  VoiceCommandPhase.recognized => 'voiceRecognized',
                  VoiceCommandPhase.executing => 'voiceExecuting',
                  VoiceCommandPhase.unrecognized => 'voiceUnrecognized',
                  VoiceCommandPhase.error => 'failed',
                  _ => 'listeningWaiting',
                }) : settings.t('listenOff')),
                value: listener.enabled,
                onChanged: (value) async {
                  settings.voiceCommands = value;
                  if (value) { await listener.enable(); } else { await listener.disable(); }
                  settings.voiceCommands = listener.enabled;
                  await settings.save();
                },
              )),
                if (listener.error != null) Semantics(liveRegion: true, child: Text(listener.error!,
                  style: TextStyle(color: Theme.of(context).colorScheme.error))),
              ]);
            }),
            const Divider(height: 20, indent: 16, endIndent: 16),
            Padding(padding: const EdgeInsets.symmetric(horizontal: 10), child: SpeechControls(settings: settings)),
          ])),
          const SizedBox(height: 18),
          Row(children: [
            const Icon(Icons.shield_outlined, size: 18, color: NazraColors.violet), const SizedBox(width: 8),
            Expanded(child: Text(settings.t('privacyNote'), style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600))),
          ]),
          const SizedBox(height: 8),
          Text(settings.t('warning'), style: const TextStyle(fontSize: 13)),
        ])),
      ]),
    );
  }
}

/// Gradient greeting block under the app bar with the live connection pill.
class _HomeHeader extends StatelessWidget {
  const _HomeHeader({required this.settings});
  final AppSettings settings;
  static const top = Color(0xFF171156);
  @override
  Widget build(BuildContext context) => Container(
    clipBehavior: Clip.antiAlias,
    decoration: const BoxDecoration(
      borderRadius: BorderRadius.vertical(bottom: Radius.circular(36)),
      gradient: LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter,
        colors: [top, Color(0xFF3B1F9E), Color(0xFF4F2FC4)])),
    child: Stack(children: [
      Positioned(right: -40, top: -30, child: Container(width: 170, height: 170,
        decoration: BoxDecoration(shape: BoxShape.circle, color: Colors.white.withValues(alpha: .06)))),
      Positioned(right: 60, bottom: -50, child: Container(width: 110, height: 110,
        decoration: BoxDecoration(shape: BoxShape.circle, color: const Color(0xFF1055D6).withValues(alpha: .35)))),
      Padding(padding: const EdgeInsets.fromLTRB(22, 6, 22, 28), child: Column(
        crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(settings.t('hello'), style: const TextStyle(color: Colors.white70, fontSize: 18, fontWeight: FontWeight.w600)),
        const SizedBox(height: 4),
        Text(settings.t('howHelp'), style: const TextStyle(color: Colors.white, fontSize: 28, fontWeight: FontWeight.w900, height: 1.15)),
        const SizedBox(height: 16),
        ConnectionStatus(settings: settings, onDark: true),
      ])),
    ]),
  );
}

/// Home card fed by GET /memory/summary: how much Nazra remembers, the latest (face-blurred) frame,
/// and the objects it saw in the last 30 minutes. Refreshes every minute.
class MemoryCard extends StatefulWidget {
  const MemoryCard({super.key, required this.settings, required this.api, required this.onOpen});
  final AppSettings settings;
  final NazraApi api;
  final VoidCallback onOpen;
  @override
  State<MemoryCard> createState() => _MemoryCardState();
}

class _MemoryCardState extends State<MemoryCard> {
  MemorySummary? summary;
  bool failed = false;
  bool routeMissing = false;
  int loadGeneration = 0;
  Timer? timer;
  @override
  void initState() {
    super.initState();
    unawaited(_load());
    timer = Timer.periodic(const Duration(seconds: 60), (_) => unawaited(_load()));
  }
  @override
  void didUpdateWidget(MemoryCard oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.api.baseUrl != widget.api.baseUrl) {
      summary = null;
      failed = false;
      routeMissing = false;
      unawaited(_load());
    }
  }
  Future<void> _load() async {
    final generation = ++loadGeneration;
    try {
      final next = await widget.api.memorySummary();
      if (mounted && generation == loadGeneration) {
        setState(() { summary = next; failed = false; routeMissing = false; });
      }
    } catch (error) {
      if (mounted && generation == loadGeneration) {
        setState(() {
          failed = true;
          routeMissing = error is DioException && error.response?.statusCode == 404;
        });
      }
    }
  }
  @override
  void dispose() { timer?.cancel(); super.dispose(); }
  List<Widget> _details(MemorySummary s) {
    final t = widget.settings.t;
    final latest = s.latestFrameId;
    return [
      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (latest != null) ...[
          NazraFrameImage(url: widget.api.frameImageUrl(latest), width: 112, height: 84),
          const SizedBox(width: 14),
        ],
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${s.framesRecent}', style: const TextStyle(color: NazraColors.violet, fontSize: 32, fontWeight: FontWeight.w900, height: 1)),
          const SizedBox(height: 2),
          Text(t('momentsRecent'), style: const TextStyle(fontSize: 13)),
          const SizedBox(height: 8),
          Text('${s.questionsToday} ${t('questionsToday')}', style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w700)),
        ])),
      ]),
      if (s.framesRecent == 0) Padding(padding: const EdgeInsets.only(top: 10), child: Text(t('noMemory'))),
      if (s.recentObjects.isNotEmpty) ...[
        const SizedBox(height: 14),
        Text(t('seenRecently'), style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: NazraColors.ink)),
        const SizedBox(height: 8),
        Wrap(spacing: 6, runSpacing: 6, children: [
          for (final name in s.recentObjects)
            NazraPill(label: name, color: NazraColors.violet, icon: Icons.label_outline_rounded),
        ]),
      ],
    ];
  }
  @override
  Widget build(BuildContext context) {
    final t = widget.settings.t;
    final s = summary;
    final offline = failed || (s != null && !s.visionOnline);
    final spoken = s == null || offline ? t('memoryCard')
        : '${t('memoryCard')}. ${s.framesRecent} ${t('momentsRecent')}. ${s.questionsToday} ${t('questionsToday')}.'
          '${s.recentObjects.isEmpty ? '' : ' ${t('seenRecently')}: ${s.recentObjects.join(', ')}.'}';
    return Semantics(button: true, label: spoken, onTap: widget.onOpen, child: ExcludeSemantics(child: Material(
      color: Colors.transparent,
      child: InkWell(onTap: widget.onOpen, borderRadius: BorderRadius.circular(24), child: NazraPanel(child: Column(
        crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          const Icon(Icons.auto_awesome_motion_rounded, color: NazraColors.violet), const SizedBox(width: 8),
          Expanded(child: Text(t('memoryCard'), style: const TextStyle(color: NazraColors.ink, fontSize: 18, fontWeight: FontWeight.w800))),
          if (s != null || failed) NazraPill(label: t(offline ? 'offline' : 'online'),
            color: offline ? const Color(0xFFDC2626) : const Color(0xFF16A34A)),
        ]),
        const SizedBox(height: 14),
        if (s == null && !failed)
          const LinearProgressIndicator(minHeight: 3)
        else if (failed)
          Text(t(routeMissing ? 'memoryRouteMissing' : 'memoryStatusUnavailable'))
        else if (offline)
          Text(t('visionOffline'))
        else
          ..._details(s!),
      ]))),
    )));
  }
}

class CameraScreen extends StatefulWidget {
  const CameraScreen({super.key, required this.settings});
  final AppSettings settings;
  @override
  State<CameraScreen> createState() => _CameraScreenState();
}

class _CameraScreenState extends State<CameraScreen> with WidgetsBindingObserver {
  final publisher = WhipPublisher();
  String? error;
  bool ready = false;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    publisher.onStatus = (status) {
      if (mounted) {
        setState(() {
          if (status == StreamStatus.failed && error == null) {
            error = widget.settings.t('iceFailed');
          }
        });
      }
    };
    publisher.initialize().then((_) { if (mounted) setState(() => ready = true); }).catchError((Object exception) {
      if (mounted) setState(() => error = readableError(exception, widget.settings.language));
    });
  }
  Future<void> _start() async {
    setState(() => error = null);
    if (widget.settings.whipUrl.isEmpty) {
      setState(() => error = widget.settings.t('configureCamera'));
      return;
    }
    final permission = await Permission.camera.request();
    if (!mounted) return;
    if (!permission.isGranted) { setState(() => error = 'Camera permission is required. Enable it in Android settings.'); return; }
    try { await publisher.start(widget.settings.whipUrl); }
    catch (e) { if (mounted) setState(() => error = readableError(e, widget.settings.language)); }
  }
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed) unawaited(publisher.stop().catchError((Object _) {}));
  }
  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    publisher.onStatus = null;
    unawaited(publisher.dispose().catchError((Object _) {}));
    super.dispose();
  }
  @override
  Widget build(BuildContext context) => Scaffold(backgroundColor: NazraColors.dark,
    body: SafeArea(child: Padding(padding: const EdgeInsets.all(16), child: Column(children: [
      Row(children: [
        IconButton(onPressed: () => Navigator.pop(context), tooltip: MaterialLocalizations.of(context).backButtonTooltip,
          icon: const Icon(Icons.arrow_back, color: Colors.white)),
        Expanded(child: Semantics(liveRegion: true, child: Text(
          '${publisher.status == StreamStatus.connected ? '● ' : '○ '}${widget.settings.t(publisher.status.name)}',
          textAlign: TextAlign.center, style: const TextStyle(color: Colors.white, fontSize: 18, fontWeight: FontWeight.bold)))),
        const SizedBox(width: 48),
      ]),
      const SizedBox(height: 12),
      Expanded(child: ClipRRect(borderRadius: BorderRadius.circular(24), child: Stack(fit: StackFit.expand, children: [
        ColoredBox(color: Colors.black, child: ready ? FaceGuard(capture: publisher.captureFrame, cover: true,
          child: RTCVideoView(publisher.renderer, mirror: false,
          objectFit: RTCVideoViewObjectFit.RTCVideoViewObjectFitCover)) : const Center(child: CircularProgressIndicator())),
        IgnorePointer(child: Padding(padding: const EdgeInsets.all(24), child: DecoratedBox(
          decoration: BoxDecoration(border: Border.all(color: Colors.white70, width: 2), borderRadius: BorderRadius.circular(28))))),
      ]))),
      if (error != null) Padding(padding: const EdgeInsets.all(8), child: Text(error!, style: const TextStyle(color: Colors.white))),
      const SizedBox(height: 16),
      if (publisher.status == StreamStatus.idle || publisher.status == StreamStatus.failed)
        FilledButton.icon(onPressed: ready ? _start : null, icon: const Icon(Icons.videocam), label: Text(widget.settings.t('startStream')))
      else ...[
        if (publisher.status == StreamStatus.connected)
          SizedBox(width: 96, height: 96, child: IconButton.filled(
            style: IconButton.styleFrom(backgroundColor: NazraColors.violet, foregroundColor: Colors.white),
            iconSize: 42, tooltip: widget.settings.t('ask'), icon: const Icon(Icons.mic),
            onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => VoiceScreen(settings: widget.settings))))),
        const SizedBox(height: 8),
        OutlinedButton.icon(style: OutlinedButton.styleFrom(foregroundColor: Colors.white),
          onPressed: () => unawaited(publisher.stop().catchError((Object exception) {
            if (mounted) setState(() => error = readableError(exception, widget.settings.language));
          })), icon: const Icon(Icons.stop), label: Text(widget.settings.t('stopStream'))),
      ],
    ]))));
}

class VoiceScreen extends StatefulWidget {
  const VoiceScreen({super.key, required this.settings, this.api});
  final AppSettings settings;
  final NazraApi? api;
  @override
  State<VoiceScreen> createState() => _VoiceScreenState();
}

class _VoiceScreenState extends State<VoiceScreen> {
  final recorder = DeviceVoiceRecorder();
  final tts = SpeechService.instance;
  CancelToken? requestToken;
  late final VoiceController controller;
  Future<void>? heldStart;
  AskResult? result;
  String? localError;
  String? speechError;
  bool listeningSuspended = false;
  /// Live "Listening → Searching memory → Answering" from WS /events (null when no server or in tests).
  LiveEvents? events;
  NazraApi get _api => widget.api ?? NazraApi(widget.settings.apiUrl);
  void _onEvents() { if (mounted) setState(() {}); }
  int get _stageIndex => switch (events?.stage) {
    AnswerStage.transcribing => 0,
    AnswerStage.searching => 1,
    AnswerStage.answering => 2,
    AnswerStage.done => 3,
    _ => -1,
  };
  void _resumeListening() {
    if (!listeningSuspended) return;
    listeningSuspended = false;
    HandsFreeController.instance.resume();
  }
  @override
  void initState() {
    super.initState();
    if (widget.api == null && widget.settings.apiUrl.isNotEmpty) {
      events = LiveEvents(NazraApi(widget.settings.apiUrl).eventsUri())..addListener(_onEvents);
      events!.connect();
    }
    controller = VoiceController(recorder, (path) async {
      await widget.settings.feedback(kind: FeedbackKind.recordingStop);
      if (widget.settings.spokenStatus) {
        await tts.speak(widget.settings.t('recordingStopped'), widget.settings.language,
          widget.settings.speechRate, remember: false);
      }
      final token = CancelToken();
      requestToken = token;
      try {
        result = await _api.ask(path, widget.settings.language, cancelToken: token);
        if (widget.settings.speakAnswers) {
          try {
            await tts.speak(result!.answer, result!.language, widget.settings.speechRate);
          } catch (_) {
            speechError = widget.settings.t('speechFailed');
          }
        }
      } finally {
        requestToken = null;
        await recorder.deleteRecording();
        _resumeListening();
      }
    }, errorFormatter: (error) => readableError(error, widget.settings.language));
    controller.onChanged = () {
      if (controller.phase == VoicePhase.error) {
        unawaited(widget.settings.feedback(error: true));
        _resumeListening();
      }
      if (controller.phase == VoicePhase.idle) _resumeListening();
      if (mounted) setState(() {});
    };
  }
  Future<void> _beginRecording() async {
    if (widget.settings.apiUrl.isEmpty) {
      setState(() => localError = widget.settings.t('configureServer'));
      return;
    }
    setState(() { localError = null; speechError = null; });
    events?.reset();
    HandsFreeController.instance.suspend();
    listeningSuspended = true;
    await HandsFreeController.instance.waitUntilIdle();
    await tts.stop();
    await widget.settings.feedback(kind: FeedbackKind.recordingStart);
    if (widget.settings.spokenStatus) {
      try {
        await tts.speak(widget.settings.t('recordingStarted'), widget.settings.language,
          widget.settings.speechRate, remember: false);
      } catch (_) { /* Recording remains available if a status cue fails. */ }
    }
    await controller.start();
  }
  Future<void> _close() async {
    requestToken?.cancel('Screen closed.');
    try {
      await controller.dispose();
    } finally {
      try { await recorder.dispose(); } finally { _resumeListening(); }
    }
  }
  @override
  void dispose() {
    controller.onChanged = null;
    events?.removeListener(_onEvents);
    events?.dispose();
    unawaited(_close().catchError((Object _) {}));
    super.dispose();
  }
  @override
  Widget build(BuildContext context) {
    final busy = controller.phase == VoicePhase.uploading || controller.phase == VoicePhase.stopping ||
        controller.phase == VoicePhase.starting;
    final recording = controller.phase == VoicePhase.recording;
    return Scaffold(appBar: AppBar(centerTitle: true, title: Text(widget.settings.t(busy ? 'processing' : result != null ? 'answer' : 'ask'))),
      body: SafeArea(child: Stack(children: [
        ListView(padding: const EdgeInsets.fromLTRB(24, 26, 24, 140), children: [
          if (busy) ...[
            const SizedBox(height: 18),
            const Center(child: NazraOrb(active: true, icon: Icons.auto_awesome_rounded)),
            const SizedBox(height: 14),
            Semantics(liveRegion: true, child: Text(widget.settings.t('processing'), textAlign: TextAlign.center,
              style: const TextStyle(color: NazraColors.ink, fontSize: 24, fontWeight: FontWeight.bold))),
            if (events != null) ...[
              const SizedBox(height: 22),
              NazraPanel(child: Column(children: [
                NazraStageStepper(current: _stageIndex, labels: [widget.settings.t('stageTranscribing'),
                  widget.settings.t('stageSearching'), widget.settings.t('stageAnswering')]),
                if ((events!.transcript ?? '').isNotEmpty) ...[
                  const SizedBox(height: 16),
                  Semantics(liveRegion: true, child: Text('${widget.settings.t('heard')}: “${events!.transcript}”',
                    textAlign: TextAlign.center,
                    style: const TextStyle(fontSize: 17, fontStyle: FontStyle.italic, color: NazraColors.ink))),
                ],
                if (events!.frames.isNotEmpty) ...[
                  const SizedBox(height: 16),
                  NazraFrameStrip(height: 64, semanticLabel: widget.settings.t('lookedAt'),
                    urls: [for (final id in events!.frames) _api.frameImageUrl(id)]),
                ],
              ])),
            ],
          ] else if (result != null && controller.phase == VoicePhase.answered) ...[
            const SizedBox(height: 8),
            NazraPanel(padding: const EdgeInsets.all(20), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                Container(width: 36, height: 36, decoration: const BoxDecoration(shape: BoxShape.circle, gradient: NazraGradients.describe),
                  child: const Icon(Icons.auto_awesome_rounded, color: Colors.white, size: 20)),
                const SizedBox(width: 10),
                Text(widget.settings.t('answer'), style: const TextStyle(color: NazraColors.violet, fontSize: 16, fontWeight: FontWeight.w800)),
              ]),
              const SizedBox(height: 14),
              Semantics(liveRegion: true, child: Text(result!.answer,
                style: const TextStyle(color: NazraColors.ink, fontSize: 25, fontWeight: FontWeight.bold, height: 1.3))),
              if (result!.confidence > 0) ...[
                const SizedBox(height: 16),
                NazraConfidence(value: result!.confidence, label: widget.settings.t('confidence')),
              ],
            ])),
            const SizedBox(height: 12),
            NazraPanel(padding: const EdgeInsets.all(16), color: NazraColors.lilac, child: Row(children: [
              const Icon(Icons.record_voice_over_rounded, color: NazraColors.violet), const SizedBox(width: 12),
              Expanded(child: Text('${widget.settings.t('question')}: ${result!.transcript}',
                style: const TextStyle(color: NazraColors.ink, fontSize: 16))),
            ])),
            if (result!.frameIds.isNotEmpty) ...[
              const SizedBox(height: 18),
              Text(widget.settings.t('lookedAt'), style: const TextStyle(color: NazraColors.ink, fontSize: 16, fontWeight: FontWeight.w800)),
              const SizedBox(height: 10),
              NazraFrameStrip(height: 96, semanticLabel: widget.settings.t('lookedAt'),
                urls: [for (final id in result!.frameIds) _api.frameImageUrl(id)]),
              const SizedBox(height: 8),
              Row(children: [
                const Icon(Icons.shield_outlined, size: 16, color: NazraColors.violet), const SizedBox(width: 6),
                Expanded(child: Text(widget.settings.t('privacyNote'), style: const TextStyle(fontSize: 13))),
              ]),
            ],
            if (speechError != null) Padding(padding: const EdgeInsets.only(top: 12),
              child: Text(speechError!, textAlign: TextAlign.center)),
            const SizedBox(height: 24),
            FilledButton.icon(onPressed: () async {
              try {
                await tts.speak(result!.answer, result!.language, widget.settings.speechRate);
                if (mounted) setState(() => speechError = null);
              } catch (_) {
                if (mounted) setState(() => speechError = widget.settings.t('speechFailed'));
              }
            }, icon: const Icon(Icons.volume_up), label: Text(widget.settings.t('playAnswer'))),
            const SizedBox(height: 14),
            OutlinedButton(onPressed: () { setState(() => result = null); }, child: Text(widget.settings.t('followUp'))),
          ] else ...[
            const SizedBox(height: 20),
            Center(child: NazraOrb(active: recording, icon: recording ? Icons.mic : Icons.graphic_eq_rounded)),
            const SizedBox(height: 28),
            Text(recording ? widget.settings.t('record') : widget.settings.t('askSubtitle'), textAlign: TextAlign.center,
              style: const TextStyle(color: NazraColors.ink, fontSize: 23, fontWeight: FontWeight.bold)),
            const SizedBox(height: 12), Text(widget.settings.t('recordHint'), textAlign: TextAlign.center),
            const SizedBox(height: 30),
            GestureDetector(
              onLongPressStart: recording ? null : (_) { heldStart = _beginRecording(); },
              onLongPressEnd: recording ? null : (_) async { await heldStart; await controller.stopAndSubmit(); },
              child: FilledButton.icon(onPressed: recording ? controller.stopAndSubmit : _beginRecording,
                icon: Icon(recording ? Icons.send : Icons.mic), label: Text(widget.settings.t(recording ? 'stopRecord' : 'record')))),
            if (recording) Padding(padding: const EdgeInsets.only(top: 12), child: OutlinedButton(onPressed: controller.cancel, child: Text(widget.settings.t('cancel')))),
            if (localError != null) Padding(padding: const EdgeInsets.only(top: 16), child: Text(localError!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
            if (controller.error != null) Padding(padding: const EdgeInsets.only(top: 16), child: Text(controller.error!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
            const SizedBox(height: 22), Text(widget.settings.t('warning'), textAlign: TextAlign.center, style: const TextStyle(fontSize: 14)),
          ],
        ]),
        const Align(alignment: Alignment.bottomCenter, child: IgnorePointer(child: NazraWave(height: 90))),
      ])));
  }
}

class HistoryScreen extends StatefulWidget {
  const HistoryScreen({super.key, required this.settings, this.api});
  final AppSettings settings;
  final NazraApi? api;
  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}
class _HistoryScreenState extends State<HistoryScreen> {
  late Future<List<QaItem>> items;
  String query = '';
  @override
  void initState() { super.initState(); _refresh(); }
  void _refresh() {
    final next = widget.api == null && widget.settings.apiUrl.isEmpty
        ? Future<List<QaItem>>.value([])
        : (widget.api ?? NazraApi(widget.settings.apiUrl)).history();
    setState(() { items = next; });
  }
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(centerTitle: true, title: Text(widget.settings.t('history')), actions: [IconButton(tooltip: widget.settings.t('refresh'), onPressed: _refresh, icon: const Icon(Icons.refresh))]),
    bottomNavigationBar: NazraBottomNav(selected: 1, home: widget.settings.t('home'), history: widget.settings.t('history'), settings: widget.settings.t('settings'),
      onSelect: (index) { if (index == 0) Navigator.popUntil(context, (route) => route.isFirst);
        if (index == 2) Navigator.push(context, MaterialPageRoute(builder: (_) => SettingsScreen(settings: widget.settings))); }),
    body: SafeArea(child: widget.api == null && widget.settings.apiUrl.isEmpty
      ? Center(child: Padding(padding: const EdgeInsets.all(24), child: Column(mainAxisSize: MainAxisSize.min, children: [
          Text(widget.settings.t('configureServer'), textAlign: TextAlign.center),
          const SizedBox(height: 16),
          OutlinedButton(onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => SettingsScreen(settings: widget.settings))),
            child: Text(widget.settings.t('settings'))),
        ])))
      : FutureBuilder<List<QaItem>>(future: items, builder: (context, snapshot) {
      if (!snapshot.hasData && !snapshot.hasError) return const Center(child: CircularProgressIndicator());
      if (snapshot.hasError) {
        return Center(child: Padding(padding: const EdgeInsets.all(24), child: Column(mainAxisSize: MainAxisSize.min, children: [
        Text(readableError(snapshot.error!, widget.settings.language), textAlign: TextAlign.center),
        const SizedBox(height: 16),
        OutlinedButton.icon(onPressed: _refresh, icon: const Icon(Icons.refresh), label: Text(widget.settings.t('refresh'))),
        ])));
      }
      final filtered = snapshot.data!.where((item) =>
        item.result.transcript.toLowerCase().contains(query.toLowerCase()) || item.result.answer.toLowerCase().contains(query.toLowerCase())).toList();
      return ListView(padding: const EdgeInsets.all(20), children: [
        TextField(onChanged: (value) => setState(() { query = value; }), decoration: InputDecoration(
          hintText: widget.settings.language == 'ar' ? 'ابحث في الأسئلة...' : 'Search your history...',
          prefixIcon: const Icon(Icons.search_rounded, color: NazraColors.violet), filled: true, fillColor: Colors.white,
          border: OutlineInputBorder(borderRadius: BorderRadius.circular(24), borderSide: const BorderSide(color: NazraColors.lilac)),
          enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(24), borderSide: const BorderSide(color: NazraColors.lilac)))),
        const SizedBox(height: 18), Text(widget.settings.t('serverHistory'), style: const TextStyle(fontSize: 14)), const SizedBox(height: 12),
        if (filtered.isEmpty) Text(widget.settings.t('empty')),
        for (final item in filtered) Padding(padding: const EdgeInsets.only(bottom: 12), child: NazraPanel(
          padding: const EdgeInsets.all(14), child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            if (item.result.frameIds.isNotEmpty)
              NazraFrameImage(url: (widget.api ?? NazraApi(widget.settings.apiUrl)).frameImageUrl(item.result.frameIds.first),
                width: 76, height: 76, radius: 18)
            else
              Container(width: 76, height: 76,
                decoration: BoxDecoration(gradient: NazraGradients.describe, borderRadius: BorderRadius.circular(18)),
                child: const Icon(Icons.chat_bubble_outline_rounded, color: Colors.white, size: 30)),
            const SizedBox(width: 14),
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(item.result.transcript, style: const TextStyle(color: NazraColors.ink, fontSize: 17, fontWeight: FontWeight.w800)),
              const SizedBox(height: 4), Text(item.result.answer, style: const TextStyle(fontSize: 15, height: 1.3)),
              const SizedBox(height: 10),
              Wrap(spacing: 8, runSpacing: 6, children: [
                NazraPill(label: historyTimestamp(item.askedAt), color: const Color(0xFF64748B), icon: Icons.schedule_rounded),
                if (item.result.confidence > 0) NazraPill(label: '${(item.result.confidence * 100).round()}%',
                  icon: Icons.verified_rounded,
                  color: item.result.confidence >= .6 ? const Color(0xFF16A34A) : const Color(0xFFD97706)),
              ]),
            ])),
          ]))),
      ]);
    })));
}

class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key, required this.settings, this.api});
  final AppSettings settings;
  final NazraApi? api;
  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}
class _SettingsScreenState extends State<SettingsScreen> {
  late final TextEditingController apiController;
  late final TextEditingController whipController;
  String? diagnostic;
  bool checkingConnection = false;
  int checkGeneration = 0;
  @override
  void initState() {
    super.initState();
    apiController = TextEditingController(text: widget.settings.apiUrl);
    whipController = TextEditingController(text: widget.settings.whipUrl);
  }
  @override
  void dispose() { apiController.dispose(); whipController.dispose(); super.dispose(); }
  Future<void> _check() async {
    if (checkingConnection) return;
    if (apiController.text.trim().isEmpty) {
      setState(() { diagnostic = widget.settings.t('configureServer'); });
      return;
    }
    final generation = ++checkGeneration;
    final url = apiController.text.trim();
    setState(() { checkingConnection = true; diagnostic = widget.settings.t('connecting'); });
    try {
      final health = await (widget.api ?? NazraApi(url)).health()
        .timeout(const Duration(seconds: 15));
      if (mounted && generation == checkGeneration && apiController.text.trim() == url) {
        setState(() => diagnostic = health.mock
          ? '${widget.settings.t('connectedReady')} (mock)' : widget.settings.t('connectedReady'));
      }
    } catch (e) {
      if (mounted && generation == checkGeneration && apiController.text.trim() == url) {
        setState(() => diagnostic = readableError(e, widget.settings.language));
      }
    } finally {
      if (mounted) {
        setState(() {
          checkingConnection = false;
          if (generation == checkGeneration && apiController.text.trim() != url) {
            diagnostic = widget.settings.t('addressChanged');
          }
        });
      }
    }
  }
  Future<void> _save() async {
    checkGeneration++;
    bool validUrl(String text) {
      if (text.isEmpty) return true;
      final uri = Uri.tryParse(text);
      return uri != null && uri.hasAuthority && ['http', 'https'].contains(uri.scheme);
    }
    if (!validUrl(apiController.text.trim()) || !validUrl(whipController.text.trim())) {
      setState(() => diagnostic = widget.settings.language == 'ar' ? 'أدخل رابط خادم صحيحًا.' : 'Enter valid HTTP or HTTPS server URLs.'); return;
    }
    widget.settings.apiUrl = apiController.text.trim().replaceAll(RegExp(r'/$'), '');
    widget.settings.whipUrl = whipController.text.trim();
    await widget.settings.save();
    if (mounted) setState(() => diagnostic = widget.settings.language == 'ar' ? 'حُفظت الإعدادات.' : 'Settings saved.');
  }
  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(centerTitle: true, title: Text(widget.settings.t('settings'))),
    bottomNavigationBar: NazraBottomNav(selected: 2, home: widget.settings.t('home'), history: widget.settings.t('history'), settings: widget.settings.t('settings'),
      onSelect: (index) { if (index == 0) Navigator.popUntil(context, (route) => route.isFirst);
        if (index == 1) Navigator.push(context, MaterialPageRoute(builder: (_) => HistoryScreen(settings: widget.settings))); }),
    body: SafeArea(child: ListView(padding: const EdgeInsets.all(24), children: [
      NazraSectionHeader(icon: Icons.record_voice_over_rounded, title: widget.settings.t('voiceSection')),
      const SizedBox(height: 10),
      Text(widget.settings.t('language'), style: const TextStyle(fontSize: 18)),
      const SizedBox(height: 12),
      SegmentedButton<String>(segments: const [ButtonSegment(value: 'en', label: Text('English')), ButtonSegment(value: 'ar', label: Text('العربية'))],
        selected: {widget.settings.language}, onSelectionChanged: (value) {
          widget.settings.language = value.first; widget.settings.save(); setState(() {});
        }),
      const SizedBox(height: 28),
      SwitchListTile(title: Text(widget.settings.t('enableVoice')), value: widget.settings.voiceCommands,
        onChanged: (value) async {
          widget.settings.voiceCommands = value;
          if (value) { await HandsFreeController.instance.enable(); }
          else { await HandsFreeController.instance.disable(); }
          widget.settings.voiceCommands = HandsFreeController.instance.enabled;
          await widget.settings.save();
        }),
      SwitchListTile(title: Text(widget.settings.t('speak')), value: widget.settings.speakAnswers,
        onChanged: (value) { widget.settings.speakAnswers = value; widget.settings.save(); }),
      Text(widget.settings.t('rate'), style: const TextStyle(fontSize: 18)),
      const SizedBox(height: 8),
      SegmentedButton<double>(segments: [
        ButtonSegment(value: 0.35, label: Text(widget.settings.t('slow'))),
        ButtonSegment(value: 0.5, label: Text(widget.settings.t('normal'))),
        ButtonSegment(value: 0.7, label: Text(widget.settings.t('fast'))),
      ], selected: {widget.settings.speechRate == 0.35 || widget.settings.speechRate == 0.7
          ? widget.settings.speechRate : 0.5}, onSelectionChanged: (value) {
        widget.settings.speechRate = value.first; widget.settings.save();
      }),
      const SizedBox(height: 28),
      NazraSectionHeader(icon: Icons.accessibility_new_rounded, title: widget.settings.t('accessSection')),
      const SizedBox(height: 10),
      Text('${widget.settings.t('textSize')}: ${(widget.settings.textScale * 100).round()}%'),
      Slider(value: widget.settings.textScale, min: 1, max: 1.5, divisions: 5, label: '${(widget.settings.textScale * 100).round()}%',
        onChanged: (value) { widget.settings.textScale = value; widget.settings.save(); }),
      SwitchListTile(title: Text(widget.settings.t('highContrast')), value: widget.settings.highContrast,
        onChanged: (value) { widget.settings.highContrast = value; widget.settings.save(); }),
      SwitchListTile(title: Text(widget.settings.t('largeControls')), value: widget.settings.largeControls,
        onChanged: (value) { widget.settings.largeControls = value; widget.settings.save(); }),
      SwitchListTile(title: Text(widget.settings.t('vibration')), value: widget.settings.vibration,
        onChanged: (value) { widget.settings.vibration = value; widget.settings.save(); }),
      SwitchListTile(title: Text(widget.settings.t('spokenStatus')), value: widget.settings.spokenStatus,
        onChanged: (value) { widget.settings.spokenStatus = value; widget.settings.save(); }),
      const SizedBox(height: 28),
      NazraSectionHeader(icon: Icons.wifi_tethering_rounded, title: widget.settings.t('connectionSection')),
      const SizedBox(height: 12),
      Text(widget.settings.t('phoneAddress'), style: const TextStyle(fontSize: 14)),
      const SizedBox(height: 12),
      TextField(controller: apiController, keyboardType: TextInputType.url, decoration: InputDecoration(labelText: widget.settings.t('apiUrl'), hintText: 'http://<computer-LAN-IP>:8000')),
      const SizedBox(height: 16),
      TextField(controller: whipController, keyboardType: TextInputType.url, decoration: InputDecoration(labelText: widget.settings.t('whipUrl'), hintText: 'http://<computer-LAN-IP>:8889/phone/whip')),
      const SizedBox(height: 20), FilledButton(onPressed: _save, child: Text(widget.settings.t('save'))),
      const SizedBox(height: 12), OutlinedButton(onPressed: checkingConnection ? null : _check, child: Text(widget.settings.t('check'))),
      if (diagnostic != null) Padding(padding: const EdgeInsets.only(top: 16), child: Semantics(liveRegion: true, child: Text(diagnostic!))),
    ])));
}

