import 'dart:async';

import 'package:flutter/material.dart';

import 'aggregator.dart';
import 'beacon_scanner.dart';
import 'bridge_client.dart';
import 'foreground_task_service.dart';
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
  final BeaconScanner _scanner = BeaconScanner();
  final BridgeClient _bridge = BridgeClient();

  final _zoneCtrl = TextEditingController();
  final _receiverCtrl = TextEditingController();
  final _urlCtrl = TextEditingController();
  final _tokenCtrl = TextEditingController();
  final _uuidCtrl = TextEditingController();

  StreamSubscription? _scanSub;
  Timer? _flushTimer;

  bool _scanning = false;
  String _sendStatus = '未送信';
  DateTime? _lastSentAt;

  /// 送信に失敗したバッチ（メモリ保持し次回tickで先に再送する簡易キュー）
  final List<List<Map<String, dynamic>>> _pending = [];
  static const int _maxPending = 20;

  @override
  void initState() {
    super.initState();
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
    });
  }

  Future<void> _saveSettings() async {
    _settings
      ..zoneId = _zoneCtrl.text.trim()
      ..receiverId = _receiverCtrl.text.trim()
      ..bridgeUrl = _urlCtrl.text.trim()
      ..token = _tokenCtrl.text.trim()
      ..targetUuid = _uuidCtrl.text.trim();
    await _settings.save();
  }

  Future<void> _toggleScan() async {
    if (_scanning) {
      await _stopScan();
    } else {
      await _startScan();
    }
  }

  Future<void> _startScan() async {
    await _saveSettings();
    if (_settings.targetUuid.isEmpty) {
      setState(() => _sendStatus = '対象UUIDを設定してください');
      return;
    }
    await ForegroundTaskService.start(zoneId: _settings.zoneId);
    _scanSub = _scanner.scan(_settings.targetUuid).listen(
      (sighting) {
        _aggregator.add(sighting);
        if (mounted) setState(() {});
      },
      onError: (Object e) {
        if (mounted) setState(() => _sendStatus = 'スキャンエラー: $e');
      },
    );
    _flushTimer =
        Timer.periodic(const Duration(seconds: 5), (_) => _flush());
    setState(() {
      _scanning = true;
      _sendStatus = 'スキャン開始（ゾーン: ${_settings.zoneId}）';
    });
  }

  Future<void> _stopScan() async {
    await _scanSub?.cancel();
    _scanSub = null;
    await _scanner.stop();
    _flushTimer?.cancel();
    await ForegroundTaskService.stop();
    setState(() {
      _scanning = false;
      _sendStatus = '停止中';
    });
  }

  Future<void> _flush() async {
    // 失敗分の再送を先に行う
    while (_pending.isNotEmpty) {
      final ok = await _bridge.postBatch(
          _settings, _pending.first, DateTime.now());
      if (!ok) {
        if (mounted) setState(() => _sendStatus = '再送失敗（保持中）');
        return;
      }
      _pending.removeAt(0);
    }
    final readings = _aggregator.buildBatchReadings();
    if (readings.isEmpty) return;
    final ok = await _bridge.postBatch(_settings, readings, DateTime.now());
    if (!mounted) return;
    if (ok) {
      _lastSentAt = DateTime.now();
      _sendStatus = '送信OK ${_lastSentAt!.toIso8601String()}';
      ForegroundTaskService.updateText(
          'ゾーン: ${_settings.zoneId}／タグ ${_aggregator.tagCount} 件受信中');
    } else {
      if (_pending.length < _maxPending) _pending.add(readings);
      _sendStatus = '送信失敗（次回再送します）';
    }
    setState(() {});
  }

  @override
  void dispose() {
    _scanSub?.cancel();
    _flushTimer?.cancel();
    for (final c in [_zoneCtrl, _receiverCtrl, _urlCtrl, _tokenCtrl, _uuidCtrl]) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final tags = _aggregator.latestByTag();
    return Scaffold(
      appBar: AppBar(
        title: Text('ビーコン受信 — ゾーン: ${_zoneCtrl.text}'),
        actions: [
          Icon(
            _scanning ? Icons.bluetooth_searching : Icons.bluetooth_disabled,
            color: _scanning ? Colors.green : null,
          ),
          const SizedBox(width: 12),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text('送信状態: $_sendStatus'),
          const SizedBox(height: 4),
          Text('受信中タグ: ${_aggregator.tagCount} 件'
              '${_pending.isEmpty ? '' : '／再送待ち ${_pending.length} 件'}'),
          const SizedBox(height: 12),
          FilledButton.icon(
            onPressed: _toggleScan,
            icon: Icon(_scanning ? Icons.stop : Icons.play_arrow),
            label: Text(_scanning ? 'スキャン停止' : 'スキャン開始'),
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
              title: Text('Minor ${t.minor}（Major ${t.major}）'),
              subtitle: Text(t.uuid),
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
          const SizedBox(height: 12),
          OutlinedButton(
            onPressed: () async {
              await _saveSettings();
              if (mounted) {
                setState(() => _sendStatus = '設定を保存しました');
              }
            },
            child: const Text('設定を保存'),
          ),
        ],
      ),
    );
  }
}
