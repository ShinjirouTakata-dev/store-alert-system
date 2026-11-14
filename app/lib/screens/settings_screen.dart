import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../services/settings_service.dart';
import '../services/ws_service.dart';
import '../theme/app_theme.dart';

class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  late TextEditingController _host;
  late TextEditingController _port;
  late TextEditingController _name;
  late TextEditingController _regs;
  late TextEditingController _minPri;

  static const roleOptions = [
    'cashier',
    'manager',
    'backyard',
    'support',
    'demo',
  ];

  @override
  void initState() {
    super.initState();
    final s = context.read<SettingsService>();
    _host = TextEditingController(text: s.host);
    _port = TextEditingController(text: '${s.port}');
    _name = TextEditingController(text: s.displayName);
    _regs = TextEditingController(text: s.registerIds.join(', '));
    _minPri = TextEditingController(text: '${s.minPriority}');
  }

  @override
  void dispose() {
    _host.dispose();
    _port.dispose();
    _name.dispose();
    _regs.dispose();
    _minPri.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final s = context.read<SettingsService>();
    final ws = context.read<WsService>();

    s.host = _host.text.trim();
    s.port = int.tryParse(_port.text.trim()) ?? 8765;
    s.displayName = _name.text.trim();
    s.registerIds = _regs.text
        .split(RegExp(r'[,、\s]+'))
        .map((e) => e.trim())
        .where((e) => e.isNotEmpty)
        .toList();
    s.minPriority = int.tryParse(_minPri.text.trim()) ?? 0;
    await s.save();

    // 再接続して subscribe し直す
    await ws.connect();

    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('設定を保存して再接続しました'),
          backgroundColor: AppTheme.surfaceHigh,
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = context.watch<SettingsService>();
    final ws = context.watch<WsService>();

    return Scaffold(
      appBar: AppBar(title: const Text('設定')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          _section('接続'),
          TextField(
            controller: _host,
            decoration: const InputDecoration(
              labelText: 'サーバIP / ホスト',
              hintText: '192.168.1.10',
            ),
            keyboardType: TextInputType.url,
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _port,
            decoration: const InputDecoration(labelText: 'ポート'),
            keyboardType: TextInputType.number,
          ),
          const SizedBox(height: 8),
          Text(
            '接続先: ${s.wsUrl}',
            style: const TextStyle(color: AppTheme.textSecondary, fontSize: 12),
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: () => ws.connect(),
                  icon: const Icon(Icons.link),
                  label: const Text('接続'),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: () => ws.disconnect(),
                  icon: const Icon(Icons.link_off),
                  label: const Text('切断'),
                ),
              ),
            ],
          ),

          const SizedBox(height: 24),
          _section('個人情報'),
          TextField(
            controller: _name,
            decoration: const InputDecoration(
              labelText: '表示名',
              hintText: '田中（レジ）',
            ),
          ),
          const SizedBox(height: 8),
          Text(
            'Client ID: ${s.clientId}',
            style: const TextStyle(color: AppTheme.textSecondary, fontSize: 12),
          ),

          const SizedBox(height: 24),
          _section('受信フィルタ（個人レベル）'),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('デモモード（全アラート受信）'),
            subtitle: const Text('展示タブレット向け。フィルタを無視します'),
            value: s.demoMode,
            onChanged: (v) {
              s.demoMode = v;
              s.save();
              ws.resubscribe();
            },
          ),
          const SizedBox(height: 8),
          const Text('役割 (roles)', style: TextStyle(color: AppTheme.textSecondary)),
          const SizedBox(height: 6),
          Wrap(
            spacing: 8,
            children: roleOptions.map((r) {
              final selected = s.roles.contains(r);
              return FilterChip(
                label: Text(r),
                selected: selected,
                onSelected: (v) {
                  if (v) {
                    s.roles = [...s.roles, r];
                  } else {
                    s.roles = s.roles.where((e) => e != r).toList();
                  }
                  s.save();
                  ws.resubscribe();
                  setState(() {});
                },
              );
            }).toList(),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _regs,
            decoration: const InputDecoration(
              labelText: '担当レジ (カンマ区切り)',
              hintText: 'R01, R02',
            ),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _minPri,
            decoration: const InputDecoration(
              labelText: '最低優先度 (これ未満は受信しない)',
              hintText: '0',
            ),
            keyboardType: TextInputType.number,
          ),

          const SizedBox(height: 24),
          _section('端末'),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('バイブレーション'),
            value: s.vibrate,
            onChanged: (v) {
              s.vibrate = v;
              s.save();
            },
          ),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('ローカル通知（Band ミラー用）'),
            subtitle: const Text('Mi Fitness がスマホ通知を Band に転送します'),
            value: s.localNotify,
            onChanged: (v) {
              s.localNotify = v;
              s.save();
            },
          ),

          const SizedBox(height: 28),
          ElevatedButton(
            onPressed: _save,
            child: const Text('保存して再接続'),
          ),
          const SizedBox(height: 12),
          Text(
            'スピーカー未導入・ウォッチのみ運用でも動作します。\n'
            '各スタッフのスマホに本アプリを入れ、担当レジ・役割を設定してください。',
            style: TextStyle(
              color: AppTheme.textSecondary.withOpacity(0.8),
              fontSize: 12,
              height: 1.4,
            ),
          ),
        ],
      ),
    );
  }

  Widget _section(String title) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Text(
        title,
        style: const TextStyle(
          color: AppTheme.accent,
          fontWeight: FontWeight.w700,
          fontSize: 13,
          letterSpacing: 0.5,
        ),
      ),
    );
  }
}
