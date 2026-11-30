import 'package:flutter/material.dart';

import 'nazra_design.dart';

/// v2 design pieces: gradients, panels, feature tiles, pills, orb, stage stepper, confidence, frame thumbnails.

abstract final class NazraGradients {
  /// Hero header and splash: deep ink → violet → blue.
  static const hero = LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight,
    colors: [Color(0xFF171156), Color(0xFF4824AD), Color(0xFF1055D6)]);
  static const describe = LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight,
    colors: [Color(0xFF6F28CF), Color(0xFF9B5CFF)]);
  static const read = LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight,
    colors: [Color(0xFF1055D6), Color(0xFF3B8BFF)]);
  static const ask = LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight,
    colors: [Color(0xFF171350), Color(0xFF4824AD)]);
  static const live = LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight,
    colors: [Color(0xFF0F766E), Color(0xFF14B8A6)]);
}

/// Soft white card with a lilac hairline, used for memory/answer/history panels.
class NazraPanel extends StatelessWidget {
  const NazraPanel({super.key, required this.child, this.padding = const EdgeInsets.all(18), this.color});
  final Widget child;
  final EdgeInsetsGeometry padding;
  final Color? color;
  @override
  Widget build(BuildContext context) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    return Container(
      width: double.infinity,
      padding: padding,
      decoration: BoxDecoration(
        color: color ?? (dark ? const Color(0xFF231C3A) : Colors.white),
        borderRadius: BorderRadius.circular(24),
        border: Border.all(color: dark ? const Color(0xFF3A3160) : NazraColors.lilac),
        boxShadow: const [BoxShadow(color: Color(0x14171350), blurRadius: 24, offset: Offset(0, 10))],
      ),
      child: Material(type: MaterialType.transparency, child: child),
    );
  }
}

/// Big full-width gradient tile for the home actions. Keeps the
/// "title. description" button semantics the screen reader (and the widget tests) rely on.
class NazraFeatureTile extends StatelessWidget {
  const NazraFeatureTile({super.key, required this.title, required this.description, required this.icon,
    required this.gradient, required this.onPressed});
  final String title;
  final String description;
  final IconData icon;
  final Gradient gradient;
  final VoidCallback onPressed;
  @override
  Widget build(BuildContext context) => Semantics(button: true, label: '$title. $description', onTap: onPressed,
    child: ExcludeSemantics(child: Material(
      color: Colors.transparent,
      child: Ink(
        decoration: BoxDecoration(gradient: gradient, borderRadius: BorderRadius.circular(26),
          boxShadow: const [BoxShadow(color: Color(0x33171350), blurRadius: 22, offset: Offset(0, 10))]),
        child: InkWell(
          onTap: onPressed, borderRadius: BorderRadius.circular(26), focusColor: Colors.white24,
          child: Container(
            constraints: const BoxConstraints(minHeight: 96),
            padding: const EdgeInsets.fromLTRB(18, 16, 14, 16),
            child: Row(children: [
              Container(width: 54, height: 54,
                decoration: BoxDecoration(color: Colors.white.withValues(alpha: .18), borderRadius: BorderRadius.circular(18),
                  border: Border.all(color: Colors.white.withValues(alpha: .28))),
                child: Icon(icon, color: Colors.white, size: 30)),
              const SizedBox(width: 16),
              Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
                Text(title, style: const TextStyle(color: Colors.white, fontSize: 19, fontWeight: FontWeight.w800)),
                const SizedBox(height: 3),
                Text(description, style: TextStyle(color: Colors.white.withValues(alpha: .86), fontSize: 14, height: 1.25)),
              ])),
              const SizedBox(width: 6),
              const Icon(Icons.arrow_forward_rounded, color: Colors.white, size: 26),
            ]),
          ),
        ),
      ),
    )));
}

/// Rounded status chip ("Connected", "Vision offline", an object name…).
class NazraPill extends StatelessWidget {
  const NazraPill({super.key, required this.label, required this.color, this.icon, this.onDark = false});
  final String label;
  final Color color;
  final IconData? icon;
  final bool onDark;
  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
    decoration: BoxDecoration(
      color: onDark ? Colors.white.withValues(alpha: .14) : color.withValues(alpha: .12),
      borderRadius: BorderRadius.circular(99),
      border: Border.all(color: onDark ? Colors.white.withValues(alpha: .25) : color.withValues(alpha: .35)),
    ),
    child: Row(mainAxisSize: MainAxisSize.min, children: [
      if (icon == null)
        Container(width: 8, height: 8, decoration: BoxDecoration(color: color, shape: BoxShape.circle))
      else
        Icon(icon, size: 16, color: onDark ? Colors.white : color),
      const SizedBox(width: 6),
      Flexible(child: Text(label, overflow: TextOverflow.ellipsis,
        style: TextStyle(color: onDark ? Colors.white : color, fontWeight: FontWeight.w700, fontSize: 13))),
    ]),
  );
}

/// Breathing gradient orb shown while listening / thinking. Respects "reduce motion".
class NazraOrb extends StatefulWidget {
  const NazraOrb({super.key, required this.active, required this.icon, this.size = 150, this.color = NazraColors.violet});
  final bool active;
  final IconData icon;
  final double size;
  final Color color;
  @override
  State<NazraOrb> createState() => _NazraOrbState();
}

class _NazraOrbState extends State<NazraOrb> with SingleTickerProviderStateMixin {
  late final AnimationController _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 1400));

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _sync();
  }

  @override
  void didUpdateWidget(NazraOrb oldWidget) {
    super.didUpdateWidget(oldWidget);
    _sync();
  }

  void _sync() {
    final reduceMotion = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    if (widget.active && !reduceMotion) {
      if (!_c.isAnimating) _c.repeat(reverse: true);
    } else {
      _c.stop();
      _c.value = 0;
    }
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ExcludeSemantics(child: SizedBox(
    width: widget.size * 1.35, height: widget.size * 1.35,
    child: AnimatedBuilder(animation: _c, builder: (context, _) {
      final t = Curves.easeInOut.transform(_c.value);
      return Stack(alignment: Alignment.center, children: [
        for (final ring in [1.35, 1.17])
          Container(width: widget.size * (ring - .12 + .12 * t), height: widget.size * (ring - .12 + .12 * t),
            decoration: BoxDecoration(shape: BoxShape.circle,
              color: widget.color.withValues(alpha: widget.active ? .07 + .05 * t : .05))),
        Container(
          width: widget.size, height: widget.size,
          decoration: BoxDecoration(shape: BoxShape.circle,
            gradient: RadialGradient(center: const Alignment(-.35, -.4), radius: .95,
              colors: [Color.lerp(widget.color, Colors.white, .35)!, widget.color, NazraColors.ink]),
            boxShadow: [BoxShadow(color: widget.color.withValues(alpha: .35 + .2 * t), blurRadius: 30 + 18 * t, spreadRadius: 2)]),
          child: Icon(widget.icon, color: Colors.white, size: widget.size * .38),
        ),
      ]);
    })));
}

/// "Transcribing → Searching memory → Answering" with the current step highlighted.
class NazraStageStepper extends StatelessWidget {
  const NazraStageStepper({super.key, required this.labels, required this.current});
  /// Step labels in order.
  final List<String> labels;
  /// Index of the active step; -1 = none yet, labels.length = all done.
  final int current;

  static const _icons = [Icons.graphic_eq_rounded, Icons.image_search_rounded, Icons.auto_awesome_rounded];
  static const _done = Color(0xFF16A34A);

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Semantics(
      liveRegion: true,
      label: current >= 0 && current < labels.length ? labels[current] : null,
      child: ExcludeSemantics(child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        for (var i = 0; i < labels.length; i++) ...[
          Expanded(child: Column(children: [
            AnimatedContainer(
              duration: const Duration(milliseconds: 250),
              width: 34, height: 34,
              decoration: BoxDecoration(shape: BoxShape.circle,
                color: i < current ? _done : i == current ? NazraColors.violet : scheme.surfaceContainerHighest,
                boxShadow: i == current ? [BoxShadow(color: NazraColors.violet.withValues(alpha: .4), blurRadius: 12)] : null),
              child: Icon(i < current ? Icons.check_rounded : _icons[i % _icons.length], size: 18,
                color: i <= current ? Colors.white : scheme.onSurfaceVariant),
            ),
            const SizedBox(height: 6),
            Text(labels[i], textAlign: TextAlign.center, maxLines: 2, overflow: TextOverflow.ellipsis,
              style: TextStyle(fontSize: 12, fontWeight: i == current ? FontWeight.w800 : FontWeight.w500,
                color: i == current ? NazraColors.violet : scheme.onSurfaceVariant)),
          ])),
          if (i < labels.length - 1)
            Container(width: 18, height: 3, margin: const EdgeInsets.only(top: 16),
              decoration: BoxDecoration(borderRadius: BorderRadius.circular(2),
                color: i < current ? _done : scheme.surfaceContainerHighest)),
        ],
      ])),
    );
  }
}

/// Horizontal confidence bar with a percentage.
class NazraConfidence extends StatelessWidget {
  const NazraConfidence({super.key, required this.value, required this.label});
  final double value;
  final String label;
  @override
  Widget build(BuildContext context) {
    final v = value.clamp(0.0, 1.0);
    final color = v >= .6 ? const Color(0xFF16A34A) : v >= .35 ? const Color(0xFFD97706) : const Color(0xFFDC2626);
    final pct = (v * 100).round();
    return Semantics(label: '$label $pct%', child: ExcludeSemantics(child: Row(children: [
      Text(label, style: TextStyle(fontSize: 13, color: Theme.of(context).colorScheme.onSurfaceVariant)),
      const SizedBox(width: 10),
      Expanded(child: ClipRRect(borderRadius: BorderRadius.circular(6),
        child: LinearProgressIndicator(value: v, minHeight: 8, color: color, backgroundColor: color.withValues(alpha: .15)))),
      const SizedBox(width: 10),
      Text('$pct%', style: TextStyle(fontWeight: FontWeight.w800, color: color)),
    ])));
  }
}

/// Row of stored-frame thumbnails ("what Nazra looked at"). Frames are face-blurred on the server.
class NazraFrameStrip extends StatelessWidget {
  const NazraFrameStrip({super.key, required this.urls, this.height = 86, this.semanticLabel});
  final List<String> urls;
  final double height;
  final String? semanticLabel;
  @override
  Widget build(BuildContext context) {
    if (urls.isEmpty) return const SizedBox.shrink();
    return Semantics(label: semanticLabel, child: ExcludeSemantics(child: SizedBox(height: height,
      child: ListView.separated(
        scrollDirection: Axis.horizontal,
        itemCount: urls.length,
        separatorBuilder: (context, i) => const SizedBox(width: 10),
        itemBuilder: (context, i) => NazraFrameImage(url: urls[i], width: height * 4 / 3, height: height),
      ))));
  }
}

class NazraFrameImage extends StatelessWidget {
  const NazraFrameImage({super.key, required this.url, required this.width, required this.height, this.radius = 16});
  final String url;
  final double width;
  final double height;
  final double radius;
  @override
  Widget build(BuildContext context) => ClipRRect(
    borderRadius: BorderRadius.circular(radius),
    child: Container(width: width, height: height, color: NazraColors.lilac,
      child: Image.network(url, width: width, height: height, fit: BoxFit.cover, gaplessPlayback: true,
        errorBuilder: (context, error, stack) =>
          const Center(child: Icon(Icons.image_not_supported_outlined, color: NazraColors.violet)),
        loadingBuilder: (context, child, progress) => progress == null ? child
          : const Center(child: SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))))),
  );
}

/// Settings section title with a soft icon badge.
class NazraSectionHeader extends StatelessWidget {
  const NazraSectionHeader({super.key, required this.icon, required this.title});
  final IconData icon;
  final String title;
  @override
  Widget build(BuildContext context) => Semantics(header: true, child: Row(children: [
    Container(width: 38, height: 38,
      decoration: BoxDecoration(color: NazraColors.lilac, borderRadius: BorderRadius.circular(12)),
      child: Icon(icon, color: NazraColors.violet, size: 22)),
    const SizedBox(width: 12),
    Expanded(child: Text(title, style: const TextStyle(color: NazraColors.ink, fontSize: 21, fontWeight: FontWeight.w800))),
  ]));
}
