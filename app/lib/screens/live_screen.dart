import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:vibration/vibration.dart';

import '../services/notification_service.dart';

import '../models/alert_event.dart';
import 'clock_screen.dart';
import '../services/settings_service.dart';
import '../services/ws_service.dart';
import '../theme/app_theme.dart';
import '../widgets/alert_card.dart';
import '../widgets/status_header.dart';

class LiveScreen extends StatefulWidget {
  const LiveScreen({super.key});

  @override
  State<LiveScreen> createState() => _LiveScreenState();
}

class _LiveScreenState extends State<LiveScreen>
    with SingleTickerProviderStateMixin {
  late AnimationController _ripple;
  AlertEvent? _flashEvent;
  int _lastPulse = 0;

  @override
  void initState() {
    super.initState();
    _ripple = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1200),
    );
  }

  @override
  void dispose() {
    _ripple.dispose();
    super.dispose();
  }

  Future<void> _onNewAlert(AlertEvent event, SettingsService settings) async {
    setState(() => _flashEvent = event);
    _ripple.forward(from: 0);
    if (settings.vibrate) {
      try {
        if (await Vibration.hasVibrator() ?? false) {
          Vibration.vibrate(duration: 400, amplitude: 180);
        }
      } catch (_) {}
    }
    // Mi Fitness → Band 11 ミラー用
    if (settings.localNotify) {
      try {
        await NotificationService.instance.showAlert(event);
      } catch (_) {}
    }
  }

  @override
  Widget build(BuildContext context) {
    final ws = context.watch<WsService>();
    final settings = context.watch<SettingsService>();

    // 新しいパルスを検知
    if (ws.pulseTick.value != _lastPulse && ws.latestAlert != null) {
      _lastPulse = ws.pulseTick.value;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _onNewAlert(ws.latestAlert!, settings);
      });
    }

    final hasAlert = ws.latestAlert != null;
    final alertColor = ws.latestAlert?.color ?? AppTheme.accent;

    return Scaffold(
      body: Stack(
        children: [
          // 背景リップル
          if (hasAlert)
            AnimatedBuilder(
              animation: _ripple,
              builder: (context, _) {
                final t = Curves.easeOut.transform(_ripple.value);
                return CustomPaint(
                  painter: _RipplePainter(
                    progress: t,
                    color: alertColor.withOpacity(0.35 * (1 - t)),
                  ),
                  size: Size.infinite,
                );
              },
            ),

          Column(
            children: [
              SafeArea(
                bottom: false,
                child: StatusHeader(
                  state: ws.state,
                  error: ws.lastError,
                  onClockTap: () => Navigator.of(context).push(
                    MaterialPageRoute(builder: (_) => const ClockScreen()),
                  ),
                ),
              ),

              // メインステータスエリア
              Expanded(
                flex: 3,
                child: _HeroArea(
                  hasAlert: hasAlert,
                  event: ws.latestAlert,
                  color: alertColor,
                  onDemo: () {
                    ws.injectDemoAlert(
                      title: '展示デモ',
                      message: 'Xiaomi Smart Band 11 への通知デモです',
                      priority: 60,
                      color: '#FF3B30',
                      registerId: 'R01',
                    );
                  },
                ),
              ),

              // 直近履歴
              Expanded(
                flex: 2,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Padding(
                      padding: EdgeInsets.fromLTRB(20, 8, 20, 4),
                      child: Text(
                        '直近の報知',
                        style: TextStyle(
                          color: AppTheme.textSecondary,
                          fontSize: 13,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                    Expanded(
                      child: ws.history.isEmpty
                          ? const Center(
                              child: Text(
                                '待機中 — 報知が届くとここに表示されます',
                                style: TextStyle(color: AppTheme.textSecondary),
                              ),
                            )
                          : ListView.builder(
                              padding: const EdgeInsets.only(bottom: 16),
                              itemCount: ws.history.length.clamp(0, 20),
                              itemBuilder: (context, i) {
                                final e = ws.history[i];
                                return AlertCard(
                                  event: e,
                                  highlight: i == 0,
                                );
                              },
                            ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _HeroArea extends StatelessWidget {
  final bool hasAlert;
  final AlertEvent? event;
  final Color color;
  final VoidCallback onDemo;

  const _HeroArea({
    required this.hasAlert,
    required this.event,
    required this.color,
    required this.onDemo,
  });

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 24),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            AnimatedContainer(
              duration: const Duration(milliseconds: 400),
              width: hasAlert ? 96 : 72,
              height: hasAlert ? 96 : 72,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: (hasAlert ? color : AppTheme.accent).withOpacity(0.15),
                border: Border.all(
                  color: hasAlert ? color : AppTheme.accent,
                  width: 2.5,
                ),
                boxShadow: [
                  BoxShadow(
                    color: (hasAlert ? color : AppTheme.accent).withOpacity(0.4),
                    blurRadius: hasAlert ? 32 : 16,
                    spreadRadius: hasAlert ? 4 : 0,
                  ),
                ],
              ),
              child: Icon(
                hasAlert
                    ? (event?.iconData ?? Icons.notifications_active)
                    : Icons.sensors_rounded,
                size: hasAlert ? 44 : 32,
                color: hasAlert ? color : AppTheme.accent,
              ),
            ),
            const SizedBox(height: 20),
            AnimatedDefaultTextStyle(
              duration: const Duration(milliseconds: 300),
              style: TextStyle(
                fontSize: hasAlert ? 32 : 28,
                fontWeight: FontWeight.w800,
                height: 1.2,
                color: hasAlert ? color : AppTheme.textPrimary,
                letterSpacing: 0.5,
              ),
              child: Text(
                hasAlert ? (event?.title ?? 'アラート') : '待機中',
                textAlign: TextAlign.center,
              ),
            ),
            const SizedBox(height: 10),
            Text(
              hasAlert
                  ? (event?.message ?? '')
                  : '店舗報知を監視しています',
              textAlign: TextAlign.center,
              style: const TextStyle(
                color: AppTheme.textSecondary,
                fontSize: 15,
                height: 1.4,
              ),
            ),
            if (hasAlert && event?.registerId != null) ...[
              const SizedBox(height: 12),
              Container(
                padding:
                    const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
                decoration: BoxDecoration(
                  color: AppTheme.info.withOpacity(0.15),
                  borderRadius: BorderRadius.circular(20),
                ),
                child: Text(
                  'レジ ${event!.registerId}',
                  style: const TextStyle(
                    color: AppTheme.info,
                    fontWeight: FontWeight.w700,
                    fontSize: 14,
                  ),
                ),
              ),
            ],
            const SizedBox(height: 24),
            TextButton.icon(
              onPressed: onDemo,
              icon: const Icon(Icons.play_circle_outline, size: 18),
              label: const Text('デモ発火'),
              style: TextButton.styleFrom(
                foregroundColor: AppTheme.textSecondary,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _RipplePainter extends CustomPainter {
  final double progress;
  final Color color;

  _RipplePainter({required this.progress, required this.color});

  @override
  void paint(Canvas canvas, Size size) {
    final center = Offset(size.width / 2, size.height * 0.28);
    final maxR = size.shortestSide * 0.9;
    final paint = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 3;
    canvas.drawCircle(center, maxR * progress, paint);
    canvas.drawCircle(center, maxR * progress * 0.65, paint..strokeWidth = 2);
  }

  @override
  bool shouldRepaint(covariant _RipplePainter old) =>
      old.progress != progress || old.color != color;
}
