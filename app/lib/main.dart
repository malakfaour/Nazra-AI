import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'services/device_voice.dart';
import 'services/nazra_api.dart';
import 'services/voice_controller.dart';
import 'services/whip_publisher.dart';
import 'ui/nazra_design.dart';

void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final settings = AppSettings();
  await settings.load();
  runApp(NazraApp(settings: settings));
}

class AppSettings extends ChangeNotifier {
  String language = 'en';
  String apiUrl = 'http://10.0.2.2:8000';
  String whipUrl = 'http://10.0.2.2:8889/phone/whip';
  bool speakAnswers = true;
  double speechRate = 0.5;
  bool highContrast = false;
  double textScale = 1.0;
  Future<void> load() async {
    final p = await SharedPreferences.getInstance();
    language = p.getString('language') ?? language;
    apiUrl = p.getString('apiUrl') ?? apiUrl;
    whipUrl = p.getString('whipUrl') ?? whipUrl;
    speakAnswers = p.getBool('speakAnswers') ?? speakAnswers;
    speechRate = p.getDouble('speechRate') ?? speechRate;
    highContrast = p.getBool('highContrast') ?? highContrast;
    textScale = p.getDouble('textScale') ?? textScale;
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
    await p.setDouble('textScale', textScale);
    notifyListeners();
  }
  String t(String key) => labels[key]?[language] ?? key;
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
  'record': {'en':'Start recording','ar':'ابدأ التسجيل'},
  'recordHint': {'en':'Hold to talk and release to send, or tap to start and stop.','ar':'اضغط مطولاً للتحدث ثم ارفع إصبعك للإرسال، أو اضغط للبدء والإيقاف.'},
  'stopRecord': {'en':'Stop and send','ar':'أوقف وأرسل'},
  'cancel': {'en':'Cancel recording','ar':'ألغِ التسجيل'},
  'processing': {'en':'Processing your question','ar':'جارٍ معالجة سؤالك'},
  'question': {'en':'Question','ar':'السؤال'},
  'answer': {'en':'Answer','ar':'الإجابة'},
  'warning': {'en':'AI answers may be uncertain. Keep using your usual mobility aids.','ar':'قد تكون إجابات الذكاء الاصطناعي غير مؤكدة. واصل استخدام وسائل التنقل المعتادة.'},
  'serverHistory': {'en':'This server session only. Entries reset when the backend restarts.','ar':'لهذه الجلسة على الخادم فقط. تُحذف الإجابات عند إعادة تشغيله.'},
  'empty': {'en':'No questions yet.','ar':'لا توجد أسئلة بعد.'},
  'language': {'en':'Language','ar':'اللغة'},
  'speak': {'en':'Speak answers','ar':'اقرأ الإجابات صوتياً'},
  'rate': {'en':'Speech rate','ar':'سرعة الكلام'},
  'apiUrl': {'en':'Backend URL','ar':'عنوان الخادم'},
  'whipUrl': {'en':'WHIP URL','ar':'عنوان بث WHIP'},
  'check': {'en':'Check connection','ar':'تحقق من الاتصال'},
  'save': {'en':'Save settings','ar':'احفظ الإعدادات'},
  'refresh': {'en':'Refresh','ar':'تحديث'},
};

class NazraApp extends StatelessWidget {
  const NazraApp({super.key, required this.settings});
  final AppSettings settings;
  @override
  Widget build(BuildContext context) => AnimatedBuilder(animation: settings, builder: (context, _) => MaterialApp(
    title: 'Nazra AI', debugShowCheckedModeBanner: false,
    locale: Locale(settings.language),
    supportedLocales: const [Locale('en'), Locale('ar')],
    localizationsDelegates: const [GlobalMaterialLocalizations.delegate, GlobalWidgetsLocalizations.delegate, GlobalCupertinoLocalizations.delegate],
    builder: (context, child) => Directionality(textDirection: settings.language == 'ar' ? TextDirection.rtl : TextDirection.ltr,
      child: MediaQuery(data: MediaQuery.of(context).copyWith(
        textScaler: TextScaler.linear(MediaQuery.textScalerOf(context).scale(1) * settings.textScale)), child: child!)),
    theme: ThemeData(scaffoldBackgroundColor: settings.highContrast ? Colors.white : NazraColors.canvas,
      colorScheme: ColorScheme.fromSeed(seedColor: NazraColors.violet, surface: settings.highContrast ? Colors.white : NazraColors.canvas), useMaterial3: true,
      textTheme: const TextTheme(bodyLarge: TextStyle(fontSize: 18), titleLarge: TextStyle(fontSize: 25, fontWeight: FontWeight.bold)),
      filledButtonTheme: FilledButtonThemeData(style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(64))),
      outlinedButtonTheme: OutlinedButtonThemeData(style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(56)))),
    home: SplashScreen(settings: settings),
  ));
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
  @override
  Widget build(BuildContext context) => Scaffold(body: Container(
    decoration: const BoxDecoration(gradient: LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight,
      colors: [Color(0xFF171156), Color(0xFF4824AD), Color(0xFF22135E)])),
    child: SafeArea(child: Stack(children: [
      const Align(alignment: Alignment.bottomCenter, child: NazraWave(height: 180)),
      Center(child: Column(mainAxisSize: MainAxisSize.min, children: [
        const NazraLogo(size: 110, color: Colors.white), const SizedBox(height: 12),
        const Text('Nazra', style: TextStyle(color: Colors.white, fontSize: 48, fontWeight: FontWeight.bold)),
        const Text('نظرة', style: TextStyle(color: Colors.white, fontSize: 34, fontWeight: FontWeight.bold)),
        const SizedBox(height: 22), Text(widget.settings.t('tagline'), style: const TextStyle(color: Colors.white, fontSize: 18)),
      ])),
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
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(centerTitle: true, title: const NazraLogo(size: 44), actions: [IconButton(
      tooltip: settings.t('settings'), icon: const Icon(Icons.settings_outlined),
      onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => SettingsScreen(settings: settings))))]),
    bottomNavigationBar: NazraBottomNav(selected: 0, home: settings.t('home'), history: settings.t('history'), settings: settings.t('settings'),
      onSelect: (index) { if (index == 1) Navigator.push(context, MaterialPageRoute(builder: (_) => HistoryScreen(settings: settings)));
        if (index == 2) Navigator.push(context, MaterialPageRoute(builder: (_) => SettingsScreen(settings: settings))); }),
    body: SafeArea(child: ListView(padding: const EdgeInsets.all(22), children: [
      const SizedBox(height: 10), Text(settings.t('hello'), style: const TextStyle(color: NazraColors.ink, fontSize: 28, fontWeight: FontWeight.bold)),
      Text(settings.t('howHelp'), style: const TextStyle(color: NazraColors.ink, fontSize: 20)),
      const SizedBox(height: 22),
      NazraActionCard(icon: Icons.camera_alt_rounded, title: settings.t('startCamera'), subtitle: settings.t('cameraSubtitle'), color: NazraColors.blue,
        onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => CameraScreen(settings: settings)))),
      const SizedBox(height: 14),
      NazraActionCard(icon: Icons.mic_rounded, title: settings.t('ask'), subtitle: settings.t('askSubtitle'), color: NazraColors.violet,
        onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => VoiceScreen(settings: settings)))),
      const SizedBox(height: 14),
      NazraActionCard(icon: Icons.history_rounded, title: settings.t('history'), subtitle: settings.t('pastSubtitle'), color: NazraColors.lilac, darkText: true,
        onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => HistoryScreen(settings: settings)))),
      const SizedBox(height: 22),
      Semantics(liveRegion: true, child: Text(settings.t('idle'), textAlign: TextAlign.center)),
      const SizedBox(height: 8), Text(settings.t('warning'), textAlign: TextAlign.center, style: const TextStyle(fontSize: 14)),
    ])));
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
    publisher.onStatus = (_) { if (mounted) setState(() {}); };
    publisher.initialize().then((_) { if (mounted) setState(() => ready = true); });
  }
  Future<void> _start() async {
    setState(() => error = null);
    final permission = await Permission.camera.request();
    if (!permission.isGranted) { setState(() => error = 'Camera permission is required. Enable it in Android settings.'); return; }
    try { await publisher.start(widget.settings.whipUrl); }
    catch (e) { if (mounted) setState(() => error = readableError(e)); }
  }
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed) publisher.stop();
  }
  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    publisher.onStatus = null;
    publisher.dispose();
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
        ColoredBox(color: Colors.black, child: ready ? RTCVideoView(publisher.renderer, mirror: false,
          objectFit: RTCVideoViewObjectFit.RTCVideoViewObjectFitCover) : const Center(child: CircularProgressIndicator())),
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
          onPressed: () => publisher.stop(), icon: const Icon(Icons.stop), label: Text(widget.settings.t('stopStream'))),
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
  final tts = FlutterTts();
  late final VoiceController controller;
  Future<void>? heldStart;
  AskResult? result;
  @override
  void initState() {
    super.initState();
    controller = VoiceController(recorder, (path) async {
      try {
        result = await (widget.api ?? NazraApi(widget.settings.apiUrl)).ask(path, widget.settings.language);
        if (widget.settings.speakAnswers) {
          await tts.setLanguage(result!.language == 'ar' ? 'ar' : 'en-US');
          await tts.setSpeechRate(widget.settings.speechRate);
          await tts.speak(result!.answer);
        }
      } finally { await recorder.deleteRecording(); }
    });
    controller.onChanged = () { if (mounted) setState(() {}); };
  }
  @override
  void dispose() {
    if (controller.phase == VoicePhase.recording) controller.cancel();
    recorder.dispose(); tts.stop(); super.dispose();
  }
  @override
  Widget build(BuildContext context) {
    final busy = controller.phase == VoicePhase.uploading;
    final recording = controller.phase == VoicePhase.recording;
    return Scaffold(appBar: AppBar(centerTitle: true, title: Text(widget.settings.t(busy ? 'processing' : result != null ? 'answer' : 'ask'))),
      body: SafeArea(child: Stack(children: [
        ListView(padding: const EdgeInsets.fromLTRB(24, 26, 24, 140), children: [
          if (busy) ...[
            const SizedBox(height: 70),
            const Center(child: SizedBox(width: 150, height: 150, child: CircularProgressIndicator(strokeWidth: 10, color: NazraColors.violet))),
            const SizedBox(height: 38),
            Semantics(liveRegion: true, child: Text(widget.settings.t('processing'), textAlign: TextAlign.center,
              style: const TextStyle(color: NazraColors.ink, fontSize: 24, fontWeight: FontWeight.bold))),
          ] else if (result != null && !recording) ...[
            const SizedBox(height: 35),
            const Center(child: Icon(Icons.check_circle_rounded, color: Color(0xFF25A980), size: 78)),
            const SizedBox(height: 26),
            Text(result!.answer, textAlign: TextAlign.center,
              style: const TextStyle(color: NazraColors.ink, fontSize: 27, fontWeight: FontWeight.bold)),
            const SizedBox(height: 18),
            Text('${widget.settings.t('question')}: ${result!.transcript}', textAlign: TextAlign.center),
            const SizedBox(height: 32),
            FilledButton.icon(onPressed: () async {
              await tts.setLanguage(result!.language == 'ar' ? 'ar' : 'en-US');
              await tts.setSpeechRate(widget.settings.speechRate);
              await tts.speak(result!.answer);
            }, icon: const Icon(Icons.volume_up), label: Text(widget.settings.t('playAnswer'))),
            const SizedBox(height: 14),
            OutlinedButton(onPressed: () { setState(() => result = null); }, child: Text(widget.settings.t('followUp'))),
          ] else ...[
            const SizedBox(height: 50),
            Center(child: CircleAvatar(radius: 78, backgroundColor: NazraColors.lilac,
              child: Icon(recording ? Icons.mic : Icons.graphic_eq_rounded, size: 80, color: NazraColors.violet))),
            const SizedBox(height: 28),
            Text(recording ? widget.settings.t('record') : widget.settings.t('askSubtitle'), textAlign: TextAlign.center,
              style: const TextStyle(color: NazraColors.ink, fontSize: 23, fontWeight: FontWeight.bold)),
            const SizedBox(height: 12), Text(widget.settings.t('recordHint'), textAlign: TextAlign.center),
            const SizedBox(height: 30),
            GestureDetector(
              onLongPressStart: recording ? null : (_) { heldStart = controller.start(); },
              onLongPressEnd: recording ? null : (_) async { await heldStart; await controller.stopAndSubmit(); },
              child: FilledButton.icon(onPressed: recording ? controller.stopAndSubmit : controller.start,
                icon: Icon(recording ? Icons.send : Icons.mic), label: Text(widget.settings.t(recording ? 'stopRecord' : 'record')))),
            if (recording) Padding(padding: const EdgeInsets.only(top: 12), child: OutlinedButton(onPressed: controller.cancel, child: Text(widget.settings.t('cancel')))),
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
  void _refresh() => setState(() => items = (widget.api ?? NazraApi(widget.settings.apiUrl)).history());
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(centerTitle: true, title: Text(widget.settings.t('history')), actions: [IconButton(tooltip: widget.settings.t('refresh'), onPressed: _refresh, icon: const Icon(Icons.refresh))]),
    bottomNavigationBar: NazraBottomNav(selected: 1, home: widget.settings.t('home'), history: widget.settings.t('history'), settings: widget.settings.t('settings'),
      onSelect: (index) { if (index == 0) Navigator.popUntil(context, (route) => route.isFirst);
        if (index == 2) Navigator.push(context, MaterialPageRoute(builder: (_) => SettingsScreen(settings: widget.settings))); }),
    body: SafeArea(child: FutureBuilder<List<QaItem>>(future: items, builder: (context, snapshot) {
      if (!snapshot.hasData && !snapshot.hasError) return const Center(child: CircularProgressIndicator());
      if (snapshot.hasError) return Center(child: Padding(padding: const EdgeInsets.all(24), child: Text(readableError(snapshot.error!))));
      final filtered = snapshot.data!.where((item) =>
        item.result.transcript.toLowerCase().contains(query.toLowerCase()) || item.result.answer.toLowerCase().contains(query.toLowerCase())).toList();
      return ListView(padding: const EdgeInsets.all(20), children: [
        TextField(onChanged: (value) => setState(() => query = value), decoration: InputDecoration(
          hintText: widget.settings.language == 'ar' ? 'ابحث في الأسئلة...' : 'Search your history...',
          prefixIcon: const Icon(Icons.search), filled: true, fillColor: NazraColors.lilac,
          border: OutlineInputBorder(borderRadius: BorderRadius.circular(24), borderSide: BorderSide.none))),
        const SizedBox(height: 18), Text(widget.settings.t('serverHistory'), style: const TextStyle(fontSize: 14)), const SizedBox(height: 12),
        if (filtered.isEmpty) Text(widget.settings.t('empty')),
        for (final item in filtered) Card(color: Colors.white, elevation: 0, margin: const EdgeInsets.only(bottom: 12),
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
          child: Padding(padding: const EdgeInsets.all(18), child: Row(children: [
            const CircleAvatar(radius: 26, backgroundColor: NazraColors.lilac, child: Icon(Icons.history, color: NazraColors.violet)),
            const SizedBox(width: 15), Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(item.result.transcript, style: const TextStyle(color: NazraColors.ink, fontSize: 18, fontWeight: FontWeight.bold)),
              const SizedBox(height: 5), Text(item.result.answer),
              const SizedBox(height: 5), Text(item.askedAt.toLocal().toString(), style: const TextStyle(fontSize: 12)),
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
  @override
  void initState() {
    super.initState();
    apiController = TextEditingController(text: widget.settings.apiUrl);
    whipController = TextEditingController(text: widget.settings.whipUrl);
  }
  @override
  void dispose() { apiController.dispose(); whipController.dispose(); super.dispose(); }
  Future<void> _check() async {
    setState(() => diagnostic = 'Checking…');
    try {
      final health = await (widget.api ?? NazraApi(apiController.text.trim())).health();
      if (mounted) setState(() => diagnostic = health.mock ? 'Connected. Backend mock mode is on.' : 'Connected. Backend real mode is on.');
    } catch (e) { if (mounted) setState(() => diagnostic = readableError(e)); }
  }
  Future<void> _save() async {
    final api = Uri.tryParse(apiController.text.trim());
    final whip = Uri.tryParse(whipController.text.trim());
    if (api == null || whip == null || !api.hasAuthority || !whip.hasAuthority ||
        !['http','https'].contains(api.scheme) || !['http','https'].contains(whip.scheme)) {
      setState(() => diagnostic = 'Enter valid HTTP or HTTPS server URLs.'); return;
    }
    widget.settings.apiUrl = apiController.text.trim().replaceAll(RegExp(r'/$'), '');
    widget.settings.whipUrl = whipController.text.trim();
    await widget.settings.save();
    if (mounted) setState(() => diagnostic = 'Settings saved.');
  }
  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(centerTitle: true, title: Text(widget.settings.t('settings'))),
    bottomNavigationBar: NazraBottomNav(selected: 2, home: widget.settings.t('home'), history: widget.settings.t('history'), settings: widget.settings.t('settings'),
      onSelect: (index) { if (index == 0) Navigator.popUntil(context, (route) => route.isFirst);
        if (index == 1) Navigator.push(context, MaterialPageRoute(builder: (_) => HistoryScreen(settings: widget.settings))); }),
    body: SafeArea(child: ListView(padding: const EdgeInsets.all(24), children: [
      Text(widget.settings.t('language'), style: const TextStyle(color: NazraColors.ink, fontSize: 20, fontWeight: FontWeight.bold)),
      const SizedBox(height: 12),
      SegmentedButton<String>(segments: const [ButtonSegment(value: 'en', label: Text('English')), ButtonSegment(value: 'ar', label: Text('العربية'))],
        selected: {widget.settings.language}, onSelectionChanged: (value) {
          widget.settings.language = value.first; widget.settings.save(); setState(() {});
        }),
      const SizedBox(height: 28),
      Text(widget.settings.language == 'ar' ? 'إمكانية الوصول' : 'Accessibility', style: const TextStyle(color: NazraColors.ink, fontSize: 20, fontWeight: FontWeight.bold)),
      const SizedBox(height: 10),
      Text('${widget.settings.t('textSize')}: ${(widget.settings.textScale * 100).round()}%'),
      Slider(value: widget.settings.textScale, min: 1, max: 1.5, divisions: 5, label: '${(widget.settings.textScale * 100).round()}%',
        onChanged: (value) { widget.settings.textScale = value; widget.settings.save(); }),
      SwitchListTile(title: Text(widget.settings.t('highContrast')), value: widget.settings.highContrast,
        onChanged: (value) { widget.settings.highContrast = value; widget.settings.save(); }),
      SwitchListTile(title: Text(widget.settings.t('speak')), value: widget.settings.speakAnswers,
        onChanged: (value) { widget.settings.speakAnswers = value; widget.settings.save(); }),
      Text('${widget.settings.t('rate')}: ${widget.settings.speechRate.toStringAsFixed(2)}'),
      Slider(value: widget.settings.speechRate, min: 0.2, max: 0.8, divisions: 6, label: widget.settings.speechRate.toStringAsFixed(2),
        onChanged: (value) { widget.settings.speechRate = value; widget.settings.save(); }),
      const SizedBox(height: 28),
      Text(widget.settings.language == 'ar' ? 'الاتصال' : 'Connection', style: const TextStyle(color: NazraColors.ink, fontSize: 20, fontWeight: FontWeight.bold)),
      const SizedBox(height: 12),
      TextField(controller: apiController, keyboardType: TextInputType.url, decoration: InputDecoration(labelText: widget.settings.t('apiUrl'))),
      const SizedBox(height: 16),
      TextField(controller: whipController, keyboardType: TextInputType.url, decoration: InputDecoration(labelText: widget.settings.t('whipUrl'))),
      const SizedBox(height: 20), FilledButton(onPressed: _save, child: Text(widget.settings.t('save'))),
      const SizedBox(height: 12), OutlinedButton(onPressed: _check, child: Text(widget.settings.t('check'))),
      if (diagnostic != null) Padding(padding: const EdgeInsets.only(top: 16), child: Semantics(liveRegion: true, child: Text(diagnostic!))),
    ])));
}

