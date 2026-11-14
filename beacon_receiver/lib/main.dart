import 'dart:async';

import 'package:flutter/material.dart';
import 'package:google_mlkit_text_recognition/google_mlkit_text_recognition.dart';
import 'package:image_picker/image_picker.dart';
import 'package:qr_flutter/qr_flutter.dart';

import 'aggregator.dart';
import 'foreground_task_service.dart';
import 'monitor_window.dart';
import 'qr_scan_page.dart';
import 'receiver_runtime.dart';
import 'settings.dart';
import 'settings_code.dart';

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

  /// 「監視ON」状態。スキャン中かどうかとは別に保持し、監視
  /// スケジュールの時間内だけ実スキャンを走らせるための旗。
  /// 永続化は settings.scanWasActive と一致させる。
  bool _armed = false;
  Timer? _scheduleTimer;

  @override
  void initState() {
    super.initState();
    _runtime.onChanged = () {
      if (mounted) setState(() {});
    };
    _loadSettings();
    // 監視スケジュールの開始・終了時刻をまたいだら自動で追従する。
    _scheduleTimer = Timer.periodic(
        const Duration(seconds: 30), (_) => _applySchedule());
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
    // 再起動・プロセス再生成後の自動再開：前回「監視ON」だった場合は
    // armed を立て直し、スケジュール判定経由で再開する（時間外なら
    // 次の開始時刻まで待機する）。
    _armed = _settings.scanWasActive;
    await _applySchedule();
    if (_runtime.isScanning && mounted) {
      setState(() => _autoResumed = true);
    }
  }

  MonitorWindow get _monitorWindow => MonitorWindow(
      startMin: _settings.monitorStartMin, endMin: _settings.monitorEndMin);

  /// スケジュール連動：監視ON（armed）かつ時間内ならスキャンを開始し、
  /// 時間外なら armed を維持したまま停止して待機する。
  Future<void> _applySchedule() async {
    final inWindow = !_settings.monitorScheduleEnabled ||
        _monitorWindow.contains(DateTime.now());
    final desired = _armed && inWindow;
    if (desired && !_runtime.isScanning) {
      // 対象UUIDが未設定なら開始しない（開始ボタン側で警告を出す）。
      if (_settings.targetUuid.isEmpty) return;
      await _runtime.start();
    } else if (!desired && _runtime.isScanning) {
      await _runtime.stop(markInactive: false);
      if (_armed && _settings.monitorScheduleEnabled && mounted) {
        setState(() => _runtime.statusText = '監視時間外のため待機中'
            '（開始 ${MonitorWindow.format(_settings.monitorStartMin)}）');
      }
    }
    if (mounted) setState(() {});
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

  /// カメラ転記（QR/OCR）で読み取った設定を、読み取れた項目だけ反映する。
  void _applyCode(SettingsCode code) {
    setState(() {
      if (code.uuid != null) _uuidCtrl.text = code.uuid!;
      if (code.bridgeUrl != null) _urlCtrl.text = code.bridgeUrl!;
      if (code.token != null) _tokenCtrl.text = code.token!;
      if (code.zoneId != null) _zoneCtrl.text = code.zoneId!;
      if (code.receiverId != null) _receiverCtrl.text = code.receiverId!;
    });
  }

  Future<void> _scanQr() async {
    final raw = await Navigator.of(context).push<String>(
      MaterialPageRoute(builder: (_) => const QrScanPage()),
    );
    if (raw == null || !mounted) return;
    final code = SettingsCode.parse(raw);
    if (code == null) {
      setState(() => _runtime.statusText = 'QRの内容を解釈できませんでした');
      return;
    }
    _applyCode(code);
    await _saveSettings();
    if (mounted) {
      setState(() => _runtime.statusText = 'QRコードから設定を反映しました');
    }
  }

  /// 紙の設定シート等に印刷された UUID を写真から OCR で読み取る。
  /// 読取性能の配慮: 抽出側で全角→半角・大文字化・ハイフンなし整形・
  /// OCR誤読（O→0等）の救済を行い、見つからなければ認識全文を見せて
  /// 手で直せるようにする（settings_code.dart 参照）。
  Future<void> _scanOcr() async {
    final picker = ImagePicker();
    final photo = await picker.pickImage(source: ImageSource.camera);
    if (photo == null || !mounted) return;
    final recognizer = TextRecognizer(script: TextRecognitionScript.latin);
    try {
      final result =
          await recognizer.processImage(InputImage.fromFilePath(photo.path));
      if (!mounted) return;
      final code = SettingsCode.parse(result.text);
      if (code?.uuid != null) {
        _applyCode(code!);
        await _saveSettings();
        if (mounted) {
          setState(() => _runtime.statusText = '写真からUUIDを読み取りました');
        }
      } else {
        await showDialog<void>(
          context: context,
          builder: (context) => AlertDialog(
            title: const Text('UUIDが見つかりませんでした'),
            content: SingleChildScrollView(
              child: Text('認識した文字列:\n${result.text}\n\n'
                  'UUID部分が大きく・はっきり写るように撮り直してください。'),
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.of(context).pop(),
                child: const Text('閉じる'),
              ),
            ],
          ),
        );
      }
    } finally {
      await recognizer.close();
    }
  }

  /// 現在の設定（共有項目）を QR で表示し、他の受信機へ転記させる。
  void _showSettingsQr() {
    final payload = SettingsCode.buildQrPayload(
      uuid: _uuidCtrl.text.trim(),
      bridgeUrl: _urlCtrl.text.trim(),
      token: _tokenCtrl.text.trim(),
    );
    showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('設定QR（他台への転記用）'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            QrImageView(data: payload, size: 240),
            const SizedBox(height: 8),
            const Text(
              'UUID・ブリッジURL・トークンを含みます。ゾーンIDと受信機IDは'
              '台ごとに違うため含まれません（転記後に各台で直してください）。\n'
              'トークンを含むため、関係者以外に見せないでください。',
              style: TextStyle(fontSize: 12),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(),
            child: const Text('閉じる'),
          ),
        ],
      ),
    );
  }

  Future<void> _toggleScan() async {
    if (_runtime.isScanning || _armed) {
      // 監視OFF：armed を下ろし、scanWasActive も落として完全停止する。
      _armed = false;
      await _runtime.stop();
    } else {
      await _saveSettings();
      if (_settings.targetUuid.isEmpty) {
        setState(() => _runtime.statusText = '対象UUIDを設定してください');
        return;
      }
      // 監視ON：armed を永続化し、スケジュール判定経由で開始する
      // （時間内なら即開始、時間外なら開始時刻まで待機）。
      _armed = true;
      _settings.scanWasActive = true;
      await _settings.save();
      await _applySchedule();
    }
    if (mounted) setState(() {});
  }

  /// 監視スケジュールの開始・終了時刻をピッカーで変更する。
  Future<void> _pickMonitorTime({required bool isStart}) async {
    final current =
        isStart ? _settings.monitorStartMin : _settings.monitorEndMin;
    // 1440（24:00）は TimeOfDay で表せないため 23:59 を初期表示にする。
    final initial = current >= 1440
        ? const TimeOfDay(hour: 23, minute: 59)
        : TimeOfDay(hour: current ~/ 60, minute: current % 60);
    final picked =
        await showTimePicker(context: context, initialTime: initial);
    if (picked == null || !mounted) return;
    setState(() {
      if (isStart) {
        _settings.monitorStartMin = picked.hour * 60 + picked.minute;
      } else {
        _settings.monitorEndMin = picked.hour * 60 + picked.minute;
      }
    });
    await _saveSettings();
    await _applySchedule();
  }

  @override
  void dispose() {
    _scheduleTimer?.cancel();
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
            icon: Icon(scanning || _armed ? Icons.stop : Icons.play_arrow),
            label: Text(scanning || _armed ? '監視停止' : '監視開始'),
          ),
          if (_armed && !scanning)
            const Text('（監視ON：時間外のため待機中、または開始処理中）',
                style: TextStyle(fontSize: 12)),
          const Divider(height: 32),
          const Text('監視スケジュール',
              style: TextStyle(fontWeight: FontWeight.bold)),
          const Text(
            '監視ONの間、設定した時間帯だけ自動でスキャンを開始・終了します。'
            '初期値は 00:00〜24:00（24時間）です。担当者ごとの取得可否は'
            'ブリッジ側の勤務時間ルールが正で、こちらは受信機単位の補助設定です。',
            style: TextStyle(fontSize: 12),
          ),
          SwitchListTile(
            title: const Text('時刻で自動開始・終了する'),
            value: _settings.monitorScheduleEnabled,
            onChanged: (v) async {
              setState(() => _settings.monitorScheduleEnabled = v);
              await _saveSettings();
              await _applySchedule();
            },
          ),
          Row(
            children: [
              Expanded(
                child: OutlinedButton(
                  onPressed: () => _pickMonitorTime(isStart: true),
                  child: Text(
                      '開始 ${MonitorWindow.format(_settings.monitorStartMin)}'),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: OutlinedButton(
                  onPressed: () => _pickMonitorTime(isStart: false),
                  child: Text(
                      '終了 ${MonitorWindow.format(_settings.monitorEndMin)}'),
                ),
              ),
            ],
          ),
          Row(
            children: [
              TextButton(
                onPressed: () async {
                  setState(() => _settings.monitorEndMin = 1440);
                  await _saveSettings();
                  await _applySchedule();
                },
                child: const Text('終了を24:00に設定'),
              ),
              TextButton(
                onPressed: () async {
                  setState(() {
                    _settings.monitorStartMin = 0;
                    _settings.monitorEndMin = 1440;
                  });
                  await _saveSettings();
                  await _applySchedule();
                },
                child: const Text('初期値（00:00〜24:00）に戻す'),
              ),
            ],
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
          const Text('カメラで設定（手入力の転記ミス防止）',
              style: TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 4),
          const Text(
            'UUIDのような長い文字列は手入力せず、設定シートのQRコードか、'
            '設定済みの受信機が表示する設定QRを読み取ってください。'
            '紙のUUIDしかない場合は写真からの文字読み取り（OCR）も使えます。',
            style: TextStyle(fontSize: 12),
          ),
          const SizedBox(height: 8),
          OutlinedButton.icon(
            onPressed: _scanQr,
            icon: const Icon(Icons.qr_code_scanner),
            label: const Text('QRコードを読み取る'),
          ),
          const SizedBox(height: 8),
          OutlinedButton.icon(
            onPressed: _scanOcr,
            icon: const Icon(Icons.document_scanner),
            label: const Text('UUIDを写真から読み取る（OCR）'),
          ),
          const SizedBox(height: 8),
          OutlinedButton.icon(
            onPressed: _showSettingsQr,
            icon: const Icon(Icons.qr_code),
            label: const Text('この設定をQRで表示（他台への転記用）'),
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
