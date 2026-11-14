import 'package:flutter/material.dart';

import 'aggregator.dart';
import 'foreground_task_service.dart';
import 'receiver_runtime.dart';
import 'settings.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  ForegroundTaskService.init();
  runApp(const BeaconReceiverApp());
}

class BeaconReceiverApp extends StatelessWidget {
  const BeaconReceiverApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'ビーコン受信（ブロック③-a）',
      theme: ThemeData(colorSchemeSeed: Colors.teal, useMaterial3: true),
      home: const ReceiverHomePage(),
    );
  }
}

class ReceiverHomePage extends StatefulWidget {
  const ReceiverHomePage({super.key});

  @override
  State<ReceiverHomePage> createState() => _ReceiverHomePageState();
}

class _ReceiverHomePageState extends State<ReceiverHomePage> {
  final ReceiverSettings _settings = ReceiverSettings();
  final ScanAggregator _aggregator = ScanAggregator();
  late final ReceiverRuntime _runtime =
      ReceiverRuntime(settings: _settings, aggregator: _aggregator);

  final _zoneCtrl = TextEditingController();
  final _receiverCtrl = TextEditingController();
  final _urlCtrl = TextEditingController();
  final _tokenCtrl = TextEditingController();
  final _uuidCtrl = TextEditingController();
  final _ownMinorCtrl = TextEditingController();

  bool _ignoringBattery = false;
  bool _autoResumed = false;

  @override
  void initState() {
    super.initState();
    _runtime.onChanged = () {
      if (mounted) setState(() {});
    };
    _loadSettings();
  }

  Future<void> _loadSettings() async {
    await _settings.load();
    if (!mounted) return;
    setState(() {
      _zoneCtrl.text = _settings.zoneId;
      _receiverCtrl.text = _settings.receiverId;
      _urlCtrl.text = _settings.bridgeUrl;
      _tokenCtrl.text = _settings.token;
      _uuidCtrl.text = _settings.targetUuid;
      _ownMinorCtrl.text = _settings.ownTagMinor?.toString() ?? '';
      _aggregator
        ..ownMinor = _settings.ownTagMinor
        ..excludeOwnTag = _settings.excludeOwnTag;
    });
    await _refreshBatteryStatus();
    // 再起動・プロセス再生成後の自動再開：前回スキャン中だった場合は
    // FGサービス（autoRunOnBootで復帰済み）に合わせてスキャンも再開する。
    if (_settings.scanWasActive && _settings.targetUuid.isNotEmpty) {
      await _runtime.start();
      if (mounted) setState(() => _autoResumed = true);
    }
  }

  Future<void> _refreshBatteryStatus() async {
    final ignoring =
        await ForegroundTaskService.isIgnoringBatteryOptimizations();
    if (mounted) setState(() => _ignoringBattery = ignoring);
  }

  Future<void> _saveSettings() async {
    _settings
      ..zoneId = _zoneCtrl.text.trim()
      ..receiverId = _receiverCtrl.text.trim()
      ..bridgeUrl = _urlCtrl.text.trim()
      ..token = _tokenCtrl.text.trim()
      ..targetUuid = _uuidCtrl.text.trim()
      ..ownTagMinor = int.tryParse(_ownMinorCtrl.text.trim());
    _aggregator
      ..ownMinor = _settings.ownTagMinor
      ..excludeOwnTag = _settings.excludeOwnTag;
    await _settings.save();
  }

  Future<void> _toggleScan() async {
    if (_runtime.isScanning) {
      await _runtime.stop();
    } else {
      await _saveSettings();
      if (_settings.targetUuid.isEmpty) {
        setState(() => _runtime.statusText = '対象UUIDを設定してください');
        return;
      }
      await _runtime.start();
    }
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    _runtime.dispose();
    for (final c in [
      _zoneCtrl,
      _receiverCtrl,
      _urlCtrl,
      _tokenCtrl,
      _uuidCtrl,
      _ownMinorCtrl,
    ]) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final tags = _aggregator.latestByTag();
    final scanning = _runtime.isScanning;
    return Scaffold(
      appBar: AppBar(
        title: Text('ビーコン受信 — ゾーン: ${_zoneCtrl.text}'),
        actions: [
          Icon(
            scanning ? Icons.bluetooth_searching : Icons.bluetooth_disabled,
            color: scanning ? Colors.green : null,
          ),
          const SizedBox(width: 12),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text('送信状態: ${_runtime.statusText}'),
          if (_autoResumed && scanning)
            const Text('（前回のスキャンを自動再開しました）'),
          const SizedBox(height: 4),
          Text('受信中タグ: ${_aggregator.tagCount} 件'
              '${_runtime.pendingCount == 0 ? '' : '／再送待ち ${_runtime.pendingCount} 件'}'
              '${_runtime.restartCount == 0 ? '' : '／スキャン再開 ${_runtime.restartCount} 回'}'),
          const SizedBox(height: 12),
          FilledButton.icon(
            onPressed: _toggleScan,
            icon: Icon(scanning ? Icons.stop : Icons.play_arrow),
            label: Text(scanning ? 'スキャン停止' : 'スキャン開始'),
          ),
          const Divider(height: 32),
          const Text('端末の省電力設定',
              style: TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 4),
          Text(_ignoringBattery
              ? '電池最適化: 除外済み（Dozeの影響を受けにくい状態です）'
              : '電池最適化: 未除外（画面消灯が続くとスキャンが止まることがあります。除外を推奨）'),
          const SizedBox(height: 8),
          OutlinedButton(
            onPressed: _ignoringBattery
                ? null
                : () async {
                    await ForegroundTaskService
                        .requestIgnoreBatteryOptimization();
                    await _refreshBatteryStatus();
                  },
            child: const Text('電池最適化の除外をリクエスト'),
          ),
          const Text(
            '※ メーカー独自の省電力（Xiaomi等）では、別途「自動起動の許可」と'
            'アプリの固定（タスクキル対象外）が必要な場合があります。',
            style: TextStyle(fontSize: 12),
          ),
          const Divider(height: 32),
          const Text('受信中タグ',
              style: TextStyle(fontWeight: FontWeight.bold)),
          if (tags.isEmpty)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 8),
              child: Text('（まだ受信していません）'),
            ),
          for (final t in tags)
            ListTile(
              dense: true,
              leading: const Icon(Icons.bluetooth_audio),
              title: Text('Minor ${t.minor}（Major ${t.major}）'
                  '${_aggregator.isOwnTag(t) ? '（自分のタグ）' : ''}'),
              subtitle: Text(_aggregator.isOwnTag(t) &&
                      _settings.excludeOwnTag
                  ? '${t.uuid}\n送信対象から除外中'
                  : t.uuid),
              trailing: Text('${t.rssi} dBm\n'
                  '${t.seenAt.hour.toString().padLeft(2, '0')}:'
                  '${t.seenAt.minute.toString().padLeft(2, '0')}:'
                  '${t.seenAt.second.toString().padLeft(2, '0')}'),
            ),
          const Divider(height: 32),
          const Text('受信機設定',
              style: TextStyle(fontWeight: FontWeight.bold)),
          TextField(
            controller: _zoneCtrl,
            decoration: const InputDecoration(labelText: 'ゾーンID（例: entrance）'),
          ),
          TextField(
            controller: _receiverCtrl,
            decoration: const InputDecoration(labelText: '受信機ID'),
          ),
          TextField(
            controller: _urlCtrl,
            decoration:
                const InputDecoration(labelText: 'ブリッジURL（http://…:8091/ble-scan）'),
          ),
          TextField(
            controller: _tokenCtrl,
            decoration: const InputDecoration(labelText: '認証トークン'),
            obscureText: true,
          ),
          TextField(
            controller: _uuidCtrl,
            decoration: const InputDecoration(
                labelText: '対象 iBeacon UUID（店舗UUID）'),
          ),
          const Divider(height: 32),
          const Text('従業員携帯を受信機にする場合',
              style: TextStyle(fontWeight: FontWeight.bold)),
          const Text(
            '自分の携帯を受信機にすると、自分のタグを常時最強で受信して'
            'ゾーン判定を歪めます。自分のタグの Minor を設定すると、'
            'そのタグは送信対象から外れます（受信中タグの表示には残ります）。',
            style: TextStyle(fontSize: 12),
          ),
          TextField(
            controller: _ownMinorCtrl,
            decoration: const InputDecoration(
                labelText: '自分のタグ Minor（任意・空欄なら未設定）'),
            keyboardType: TextInputType.number,
          ),
          SwitchListTile(
            title: const Text('自分のタグを送信対象から除外する'),
            value: _settings.excludeOwnTag,
            onChanged: (v) async {
              setState(() => _settings.excludeOwnTag = v);
              await _saveSettings();
            },
          ),
          const SizedBox(height: 12),
          OutlinedButton(
            onPressed: () async {
              await _saveSettings();
              if (mounted) {
                setState(() => _runtime.statusText = '設定を保存しました');
              }
            },
            child: const Text('設定を保存'),
          ),
        ],
      ),
    );
  }
}
