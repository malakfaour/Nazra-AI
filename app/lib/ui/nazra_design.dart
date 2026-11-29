import 'package:flutter/material.dart';

abstract final class NazraColors {
  static const ink = Color(0xFF171350);
  static const blue = Color(0xFF1055D6);
  static const violet = Color(0xFF6F28CF);
  static const canvas = Color(0xFFF6F4FF);
  static const lilac = Color(0xFFE9E5FF);
  static const dark = Color(0xFF28202B);
}

class NazraLogo extends StatelessWidget {
  const NazraLogo({super.key, this.size = 60, this.color = NazraColors.ink});
  final double size;
  final Color color;
  @override
  Widget build(BuildContext context) => Semantics(
    label: 'Nazra logo',
    child: ExcludeSemantics(child: SizedBox(width: size * 1.35, height: size,
      child: Stack(children: [
        Icon(Icons.remove_red_eye_rounded, color: color, size: size),
        Positioned(right: 0, top: size * .12, child: Icon(Icons.wifi_tethering_rounded, color: color, size: size * .55)),
      ]))),
  );
}

class NazraActionCard extends StatelessWidget {
  const NazraActionCard({super.key, required this.icon, required this.title, required this.subtitle, required this.color, required this.onTap, this.darkText = false});
  final IconData icon;
  final String title;
  final String subtitle;
  final Color color;
  final VoidCallback onTap;
  final bool darkText;
  @override
  Widget build(BuildContext context) {
    final foreground = darkText ? NazraColors.ink : Colors.white;
    return Semantics(button: true, label: '$title. $subtitle', onTap: onTap,
      child: ExcludeSemantics(child: InkWell(
      onTap: onTap, borderRadius: BorderRadius.circular(22), focusColor: Colors.white30,
      child: Container(
        constraints: const BoxConstraints(minHeight: 112),
        padding: const EdgeInsets.all(20),
        decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(22), boxShadow: const [BoxShadow(color: Color(0x220E0A53), blurRadius: 16, offset: Offset(0, 7))]),
        child: Row(children: [
          Icon(icon, size: 36, color: foreground), const SizedBox(width: 18),
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisAlignment: MainAxisAlignment.center, children: [
            Text(title, style: TextStyle(color: foreground, fontSize: 20, fontWeight: FontWeight.bold)),
            const SizedBox(height: 3), Text(subtitle, style: TextStyle(color: foreground, fontSize: 14)),
          ])),
          Icon(Icons.chevron_right_rounded, color: foreground, size: 30),
        ]),
      ),
    )));
  }
}

class NazraPrimaryAction extends StatelessWidget {
  const NazraPrimaryAction({super.key, required this.title, required this.description,
    required this.icon, required this.onPressed});
  final String title;
  final String description;
  final IconData icon;
  final VoidCallback onPressed;
  @override
  Widget build(BuildContext context) => Semantics(button: true, label: '$title. $description',
    onTap: onPressed, child: ExcludeSemantics(child: FilledButton.icon(
      onPressed: onPressed, icon: Icon(icon, size: 29), label: Text(title,
        style: const TextStyle(fontSize: 19, fontWeight: FontWeight.bold)),
      style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(72),
        alignment: AlignmentDirectional.centerStart, padding: const EdgeInsets.symmetric(horizontal: 20)),
    )));
}

class NazraBottomNav extends StatelessWidget {
  const NazraBottomNav({super.key, required this.selected, required this.home, required this.history, required this.settings, required this.onSelect});
  final int selected;
  final String home;
  final String history;
  final String settings;
  final ValueChanged<int> onSelect;
  @override
  Widget build(BuildContext context) => NavigationBar(
    height: 72, backgroundColor: Colors.white, indicatorColor: NazraColors.lilac,
    selectedIndex: selected, onDestinationSelected: onSelect,
    destinations: [
      NavigationDestination(icon: const Icon(Icons.home_outlined), selectedIcon: const Icon(Icons.home_rounded), label: home),
      NavigationDestination(icon: const Icon(Icons.history_rounded), label: history),
      NavigationDestination(icon: const Icon(Icons.settings_outlined), selectedIcon: const Icon(Icons.settings), label: settings),
    ],
  );
}

class NazraWave extends StatelessWidget {
  const NazraWave({super.key, this.height = 110});
  final double height;
  @override
  Widget build(BuildContext context) => SizedBox(height: height, width: double.infinity,
    child: CustomPaint(painter: _WavePainter()));
}
class _WavePainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    for (var i = 0; i < 3; i++) {
      final path = Path()..moveTo(0, size.height * (.32 + i * .14));
      path.cubicTo(size.width * .3, size.height * (.7 + i * .06), size.width * .55, size.height * (.05 + i * .12), size.width, size.height * (.45 + i * .12));
      path.lineTo(size.width, size.height); path.lineTo(0, size.height); path.close();
      canvas.drawPath(path, Paint()..color = [const Color(0xFFBA9CFF), const Color(0xFF8E62ED), const Color(0xFF5B2ABB)][i]);
    }
  }
  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}
