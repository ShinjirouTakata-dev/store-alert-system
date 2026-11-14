import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../services/japanese_calendar.dart';
import '../services/scene_scheduler.dart';

/// 時計画面（待ち受け）。
///
/// デザイン基準は docs/watchface/watchface_g_gs_hs580_424.png（候補G）:
/// GSスポーツ風アナログ時計（24時ベゼル＋赤GMT針、秒針なし）、
/// 六曜つき日付、二十四節気ストリップ、そして時間帯で表情が変わる
/// 動く Muse シーン（100パターン＋レア出現）。
class ClockScreen extends StatefulWidget {
  const ClockScreen({super.key});

  @override
  State<ClockScreen> createState() => _ClockScreenState();
}

class _ClockScreenState extends State<ClockScreen> {
  static const _bg = Color(0xFF06060A);

  final _rng = math.Random();
  Timer? _timer;
  DateTime _now = DateTime.now();
  int _tick = 0;
  late ScenePattern _pattern;
  final List<String> _recentIds = [];

  @override
  void initState() {
    super.initState();
    _pattern = _pickPattern();
    _timer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (!mounted) return;
      _tick++;
      setState(() {
        _now = DateTime.now();
        // シーンは30秒ごとに抽選し直す
        if (_tick % 30 == 0) _pattern = _pickPattern();
      });
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  ScenePattern _pickPattern() {
    final p = SceneScheduler.pick(
      DateTime.now(),
      _rng,
      recentIds: _recentIds.toSet(),
    );
    _recentIds.add(p.id);
    while (_recentIds.length > 5) {
      _recentIds.removeAt(0);
    }
    return p;
  }

  @override
  Widget build(BuildContext context) {
    final now = _now;
    final rokuyo = JapaneseCalendar.rokuyo(now);
    final sekki = JapaneseCalendar.sekki(now);
    const weekdays = ['月', '火', '水', '木', '金', '土', '日'];
    final dateText =
        '${now.month}/${now.day} ${weekdays[now.weekday - 1]}${rokuyo != null ? '・$rokuyo' : ''}';
    final digital =
        '${now.hour.toString().padLeft(2, '0')}:${now.minute.toString().padLeft(2, '0')}';

    return Scaffold(
      backgroundColor: _bg,
      appBar: AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        iconTheme: const IconThemeData(color: Color(0xFF9AA7B5)),
      ),
      body: SafeArea(
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            // メイン列
            Expanded(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 0, 8, 12),
                child: Column(
                  children: [
                    // 1. 日付＋六曜
                    Text(
                      dateText,
                      style: const TextStyle(
                        color: Color(0xFFEBEBF0),
                        fontSize: 26,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    const SizedBox(height: 10),
                    // 2. アナログ時計（画面幅の約78%）
                    Builder(builder: (context) {
                      final w = MediaQuery.of(context).size.width;
                      return CustomPaint(
                        size: Size.square(w * 0.78),
                        painter: _GsDialPainter(now),
                      );
                    }),
                    const SizedBox(height: 8),
                    // 3. デジタル時刻（秒なし）
                    Text(
                      digital,
                      style: const TextStyle(
                        color: Color(0xFFF0F0F5),
                        fontSize: 44,
                        fontWeight: FontWeight.w800,
                        letterSpacing: 2,
                      ),
                    ),
                    const SizedBox(height: 10),
                    // 5. シーンパネル
                    Expanded(
                      child: ClipRRect(
                        borderRadius: BorderRadius.circular(20),
                        child: Container(
                          width: double.infinity,
                          color: const Color(0xFF101018),
                          child: Image.asset(
                            _pattern.asset,
                            fit: BoxFit.contain,
                            errorBuilder: (_, __, ___) => Image.asset(
                              'assets/muse_idle.gif',
                              fit: BoxFit.contain,
                            ),
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(height: 8),
                    Text(
                      _pattern.caption,
                      style: TextStyle(
                        color: _pattern.rare
                            ? const Color(0xFFF9A825)
                            : const Color(0xFFC9D1D9),
                        fontSize: 16,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 10),
                    // 6. ロゴ
                    const Text(
                      'POS by TEC',
                      style: TextStyle(
                        color: Color(0xFF9696A0),
                        fontSize: 15,
                        fontWeight: FontWeight.w600,
                        letterSpacing: 1.5,
                      ),
                    ),
                  ],
                ),
              ),
            ),
            // 4. 二十四節気ストリップ（右端）
            _SekkiStrip(currentIndex: sekki.index, currentName: sekki.name),
          ],
        ),
      ),
    );
  }
}

/// 二十四節気の縦ストリップ。上が立春（1）、下が大寒（24）。
/// 過去=緑埋め、現在=橙＋節気名ラベル、未来=枠のみ。
class _SekkiStrip extends StatelessWidget {
  final int currentIndex;
  final String currentName;

  const _SekkiStrip({required this.currentIndex, required this.currentName});

  @override
  Widget build(BuildContext context) {
    const stripWidth = 18.0;
    const labelWidth = 26.0;
    return SizedBox(
      width: stripWidth + labelWidth + 10,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(0, 4, 6, 12),
        child: Column(
          children: [
            const Text(
              '節気',
              style: TextStyle(color: Color(0xFF8C8C96), fontSize: 11),
            ),
            const SizedBox(height: 4),
            Expanded(
              child: LayoutBuilder(
                builder: (context, constraints) {
                  final slot = constraints.maxHeight / 24;
                  return Stack(
                    children: [
                      // 現在節気名（現在ブロックの横に縦積み表示）
                      Positioned(
                        right: stripWidth + 4,
                        top: (currentIndex - 1) * slot,
                        child: Column(
                          children: [
                            for (final ch in currentName.split(''))
                              Text(
                                ch,
                                style: const TextStyle(
                                  color: Color(0xFFF9A825),
                                  fontSize: 15,
                                  fontWeight: FontWeight.w700,
                                  height: 1.15,
                                ),
                              ),
                          ],
                        ),
                      ),
                      // ブロック列
                      Positioned(
                        right: 0,
                        top: 0,
                        bottom: 0,
                        width: stripWidth,
                        child: Column(
                          children: [
                            for (var i = 1; i <= 24; i++)
                              Expanded(
                                child: Padding(
                                  padding:
                                      const EdgeInsets.symmetric(vertical: 1.5),
                                  child: Container(
                                    decoration: BoxDecoration(
                                      color: i < currentIndex
                                          ? const Color(0xFF3A5C54)
                                          : i == currentIndex
                                              ? const Color(0xFFF9A825)
                                              : null,
                                      border: i > currentIndex
                                          ? Border.all(
                                              color: const Color(0xFF46464E),
                                              width: 1,
                                            )
                                          : null,
                                      borderRadius: BorderRadius.circular(3),
                                    ),
                                  ),
                                ),
                              ),
                          ],
                        ),
                      ),
                    ],
                  );
                },
              ),
            ),
            const SizedBox(height: 4),
            Text(
              currentName,
              style: const TextStyle(
                color: Color(0xFFF9A825),
                fontSize: 13,
                fontWeight: FontWeight.w700,
              ),
            ),
            Text(
              '$currentIndex/24',
              style: const TextStyle(color: Color(0xFF8C8C96), fontSize: 11),
            ),
          ],
        ),
      ),
    );
  }
}

/// GSスポーツ風アナログ文字盤。
/// 外周ベゼル（濃紺）に24時数字（2時間ごと、24は赤三角）、ダイアルは深青、
/// 楔形インデックス（12時は2本）、太い時分針、赤いGMT針（24時間で1周）。
/// 秒針は置かない（バッテリー配慮）。
class _GsDialPainter extends CustomPainter {
  final DateTime now;

  _GsDialPainter(this.now);

  static const _bezelFill = Color(0xFF101622);
  static const _bezelRing = Color(0xFF78808C);
  static const _bezelNum = Color(0xFFCDD3DC);
  static const _dialFill = Color(0xFF0A1A30);
  static const _dialRing = Color(0xFFAAB2BE);
  static const _lume = Color(0xFFE9F2EC);
  static const _silver = Color(0xFFA8B0BC);
  static const _accent = Color(0xFFD9481C);
  static const _subText = Color(0xFF8C9AA8);

  Offset _pol(Offset c, double angleDeg, double r) {
    final a = angleDeg * math.pi / 180;
    return Offset(c.dx + r * math.sin(a), c.dy - r * math.cos(a));
  }

  void _text(Canvas canvas, String s, Offset center, double size, Color color,
      {FontWeight weight = FontWeight.w600}) {
    final tp = TextPainter(
      text: TextSpan(
        text: s,
        style: TextStyle(color: color, fontSize: size, fontWeight: weight),
      ),
      textDirection: TextDirection.ltr,
    )..layout();
    tp.paint(canvas, center - Offset(tp.width / 2, tp.height / 2));
  }

  void _hand(Canvas canvas, Offset c, double angleDeg, double length,
      double halfWidth, Color core) {
    final tip = _pol(c, angleDeg, length);
    final left = _pol(c, angleDeg - 90, halfWidth);
    final right = _pol(c, angleDeg + 90, halfWidth);
    final back = _pol(c, angleDeg + 180, length * 0.18);
    final edge = Path()
      ..moveTo(left.dx, left.dy)
      ..lineTo(tip.dx, tip.dy)
      ..lineTo(right.dx, right.dy)
      ..lineTo(back.dx, back.dy)
      ..close();
    canvas.drawPath(edge, Paint()..color = _silver);
    final inner = Path()
      ..moveTo(c.dx + (left.dx - c.dx) * 0.55, c.dy + (left.dy - c.dy) * 0.55)
      ..lineTo(_pol(c, angleDeg, length - length * 0.06).dx,
          _pol(c, angleDeg, length - length * 0.06).dy)
      ..lineTo(
          c.dx + (right.dx - c.dx) * 0.55, c.dy + (right.dy - c.dy) * 0.55)
      ..lineTo(back.dx, back.dy)
      ..close();
    canvas.drawPath(inner, Paint()..color = core);
  }

  @override
  void paint(Canvas canvas, Size size) {
    final c = Offset(size.width / 2, size.height / 2);
    final rB = size.width / 2; // ベゼル外半径
    final rD = rB * 0.783; // ダイアル半径

    // ベゼル
    canvas.drawCircle(c, rB, Paint()..color = _bezelFill);
    canvas.drawCircle(
      c,
      rB - 1,
      Paint()
        ..color = _bezelRing
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2,
    );
    // 24時数字（2時間ごと）。24 は赤三角マーカーで代替
    for (var h = 0; h < 24; h += 2) {
      if (h == 0) continue;
      _text(canvas, '$h', _pol(c, h * 15, rB * 0.89), rB * 0.115, _bezelNum);
    }
    final triTop = _pol(c, 0, rB * 0.89);
    final tri = Path()
      ..moveTo(triTop.dx, triTop.dy - rB * 0.075)
      ..lineTo(triTop.dx - rB * 0.05, triTop.dy + rB * 0.045)
      ..lineTo(triTop.dx + rB * 0.05, triTop.dy + rB * 0.045)
      ..close();
    canvas.drawPath(tri, Paint()..color = _accent);

    // ダイアル
    canvas.drawCircle(c, rD, Paint()..color = _dialFill);
    canvas.drawCircle(
      c,
      rD - 1,
      Paint()
        ..color = _dialRing
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2,
    );
    // 分トラック
    for (var i = 0; i < 60; i++) {
      final long = i % 5 == 0;
      final p1 = _pol(c, i * 6, rD - (long ? rD * 0.083 : rD * 0.042));
      final p2 = _pol(c, i * 6, rD - rD * 0.014);
      canvas.drawLine(
        p1,
        p2,
        Paint()
          ..color = long ? const Color(0xFFBEC6D0) : const Color(0xFF64707E)
          ..strokeWidth = long ? 2 : 1,
      );
    }
    // 楔形インデックス（12時は2本）
    void wedge(double angleDeg) {
      const halfIn = 4.6, halfOut = 2.4;
      final r1 = rD * 0.694, r2 = rD * 0.889;
      final outer = Path()
        ..moveTo(_pol(c, angleDeg - halfIn, r1).dx,
            _pol(c, angleDeg - halfIn, r1).dy)
        ..lineTo(_pol(c, angleDeg - halfOut, r2).dx,
            _pol(c, angleDeg - halfOut, r2).dy)
        ..lineTo(_pol(c, angleDeg + halfOut, r2).dx,
            _pol(c, angleDeg + halfOut, r2).dy)
        ..lineTo(_pol(c, angleDeg + halfIn, r1).dx,
            _pol(c, angleDeg + halfIn, r1).dy)
        ..close();
      canvas.drawPath(outer, Paint()..color = _silver);
      const s = 0.72;
      final inner = Path()
        ..moveTo(_pol(c, angleDeg - halfIn * s, r1 + rD * 0.028).dx,
            _pol(c, angleDeg - halfIn * s, r1 + rD * 0.028).dy)
        ..lineTo(_pol(c, angleDeg - halfOut * s, r2 - rD * 0.028).dx,
            _pol(c, angleDeg - halfOut * s, r2 - rD * 0.028).dy)
        ..lineTo(_pol(c, angleDeg + halfOut * s, r2 - rD * 0.028).dx,
            _pol(c, angleDeg + halfOut * s, r2 - rD * 0.028).dy)
        ..lineTo(_pol(c, angleDeg + halfIn * s, r1 + rD * 0.028).dx,
            _pol(c, angleDeg + halfIn * s, r1 + rD * 0.028).dy)
        ..close();
      canvas.drawPath(inner, Paint()..color = _lume);
    }

    for (var h = 0; h < 12; h++) {
      if (h == 0) {
        wedge(-5.5);
        wedge(5.5);
      } else {
        wedge(h * 30);
      }
    }
    // ダイアル内テキスト
    _text(canvas, 'POS by TEC', Offset(c.dx, c.dy - rD * 0.52), rB * 0.105,
        const Color(0xFFC3CBD5));
    _text(canvas, 'GMT SPORT', Offset(c.dx, c.dy + rD * 0.55), rB * 0.075,
        _subText);

    // GMT針（赤）: 24時間で1周、24時ベゼルを指す
    final gmtAngle = ((now.hour + now.minute / 60) / 24) * 360;
    final gTip = _pol(c, gmtAngle, rB * 0.86);
    final gBack = _pol(c, gmtAngle + 180, rD * 0.14);
    canvas.drawLine(
      gBack,
      gTip,
      Paint()
        ..color = _accent
        ..strokeWidth = rB * 0.022,
    );
    final arrow = Path()
      ..moveTo(gTip.dx, gTip.dy)
      ..lineTo(_pol(c, gmtAngle - 4, rB * 0.745).dx,
          _pol(c, gmtAngle - 4, rB * 0.745).dy)
      ..lineTo(_pol(c, gmtAngle + 4, rB * 0.745).dx,
          _pol(c, gmtAngle + 4, rB * 0.745).dy)
      ..close();
    canvas.drawPath(arrow, Paint()..color = _accent);

    // 時針・分針（秒針なし）
    final hourAngle = ((now.hour % 12) + now.minute / 60) * 30;
    final minuteAngle = (now.minute + now.second / 60) * 6;
    _hand(canvas, c, hourAngle, rD * 0.57, rD * 0.095, _lume);
    _hand(canvas, c, minuteAngle, rD * 0.85, rD * 0.075, _lume);

    // センター
    canvas.drawCircle(c, rB * 0.048, Paint()..color = const Color(0xFFC8CED8));
    canvas.drawCircle(c, rB * 0.02, Paint()..color = const Color(0xFF3C424C));
  }

  @override
  bool shouldRepaint(covariant _GsDialPainter old) => old.now != now;
}
