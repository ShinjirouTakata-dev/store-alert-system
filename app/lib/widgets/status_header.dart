import 'package:flutter/material.dart' hide ConnectionState;
import '../services/ws_service.dart';
import '../theme/app_theme.dart';

class StatusHeader extends StatelessWidget {
  final ConnectionState state;
  final String? error;
  final int clientCountHint;

  /// 時計ボタンのタップ時コールバック（null ならボタンを出さない）。
  final VoidCallback? onClockTap;

  const StatusHeader({
    super.key,
    required this.state,
    this.error,
    this.clientCountHint = 0,
    this.onClockTap,
  });

  @override
  Widget build(BuildContext context) {
    final (label, color, icon) = switch (state) {
      ConnectionState.connected => (
          '接続中',
          AppTheme.accent,
          Icons.cloud_done_rounded
        ),
      ConnectionState.connecting => (
          '接続中…',
          AppTheme.amber,
          Icons.cloud_sync_rounded
        ),
      ConnectionState.error => (
          '接続エラー',
          AppTheme.danger,
          Icons.cloud_off_rounded
        ),
      ConnectionState.disconnected => (
          '未接続',
          AppTheme.textSecondary,
          Icons.cloud_off_rounded
        ),
    };

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
      decoration: BoxDecoration(
        color: AppTheme.surface,
        border: Border(
          bottom: BorderSide(color: AppTheme.border.withOpacity(0.6)),
        ),
      ),
      child: Row(
        children: [
          // 動く Muse（アイドルアニメーション）。このアプリの通知元が
          // 一目で分かるよう、常時表示する。
          ClipRRect(
            borderRadius: BorderRadius.circular(8),
            child: Image.asset(
              'assets/muse_idle.gif',
              width: 34,
              height: 34,
              fit: BoxFit.cover,
              // アセット読込に失敗してもヘッダー自体は崩さない
              errorBuilder: (_, __, ___) => const SizedBox(width: 34, height: 34),
            ),
          ),
          const SizedBox(width: 10),
          Container(
            width: 10,
            height: 10,
            decoration: BoxDecoration(
              color: color,
              shape: BoxShape.circle,
              boxShadow: [
                BoxShadow(
                  color: color.withOpacity(0.6),
                  blurRadius: 8,
                  spreadRadius: 1,
                ),
              ],
            ),
          ),
          const SizedBox(width: 10),
          Icon(icon, size: 18, color: color),
          const SizedBox(width: 6),
          Text(
            label,
            style: TextStyle(
              color: color,
              fontWeight: FontWeight.w600,
              fontSize: 13,
            ),
          ),
          if (error != null && state == ConnectionState.error) ...[
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                error!,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  color: AppTheme.textSecondary,
                  fontSize: 11,
                ),
              ),
            ),
          ] else
            const Spacer(),
          if (onClockTap != null)
            IconButton(
              icon: const Icon(Icons.schedule, size: 20),
              color: AppTheme.textSecondary,
              tooltip: '時計',
              visualDensity: VisualDensity.compact,
              padding: EdgeInsets.zero,
              constraints: const BoxConstraints(),
              onPressed: onClockTap,
            ),
        ],
      ),
    );
  }
}
