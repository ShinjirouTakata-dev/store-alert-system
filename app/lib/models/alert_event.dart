import 'package:flutter/material.dart';
import '../theme/app_theme.dart';

class AlertEvent {
  final String eventId;
  final String ruleId;
  final String ruleName;
  final int priority;
  final String title;
  final String message;
  final DateTime timestamp;
  final String? registerId;
  final Color color;
  final String icon;
  final Map<String, dynamic> context;

  AlertEvent({
    required this.eventId,
    required this.ruleId,
    required this.ruleName,
    required this.priority,
    required this.title,
    required this.message,
    required this.timestamp,
    this.registerId,
    required this.color,
    required this.icon,
    this.context = const {},
  });

  factory AlertEvent.fromJson(Map<String, dynamic> j) {
    final colorStr = (j['color'] as String?) ?? '#FF3B30';
    return AlertEvent(
      eventId: (j['event_id'] as String?) ?? '',
      ruleId: (j['rule_id'] as String?) ?? '',
      ruleName: (j['rule_name'] as String?) ?? '',
      priority: (j['priority'] as num?)?.toInt() ?? 0,
      title: (j['title'] as String?) ?? 'アラート',
      message: (j['message'] as String?) ?? '',
      timestamp: DateTime.fromMillisecondsSinceEpoch(
        (((j['timestamp'] as num?)?.toDouble() ??
                    DateTime.now().millisecondsSinceEpoch / 1000.0) *
                1000)
            .round(),
      ),
      registerId: j['register_id']?.toString(),
      color: _parseColor(colorStr),
      icon: (j['icon'] as String?) ?? 'alert',
      context: Map<String, dynamic>.from(j['context'] as Map? ?? {}),
    );
  }

  /// [fromJson] と対になる保存・送信用シリアライズ。
  /// timestamp は fromJson 側の仕様に合わせて秒単位で書き出す。
  Map<String, dynamic> toJson() => {
        'event_id': eventId,
        'rule_id': ruleId,
        'rule_name': ruleName,
        'priority': priority,
        'title': title,
        'message': message,
        'timestamp': timestamp.millisecondsSinceEpoch / 1000.0,
        'register_id': registerId,
        'color':
            '#${(color.toARGB32() & 0xFFFFFF).toRadixString(16).padLeft(6, '0').toUpperCase()}',
        'icon': icon,
        'context': context,
      };

  static Color _parseColor(String hex) {
    try {
      var h = hex.replaceAll('#', '');
      if (h.length == 6) h = 'FF$h';
      return Color(int.parse(h, radix: 16));
    } catch (_) {
      return AppTheme.danger;
    }
  }

  IconData get iconData {
    switch (icon) {
      case 'cash':
        return Icons.payments_outlined;
      case 'orders':
        return Icons.receipt_long_outlined;
      case 'inventory':
        return Icons.inventory_2_outlined;
      case 'error':
        return Icons.error_outline;
      default:
        return Icons.notifications_active_outlined;
    }
  }
}
