import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:uuid/uuid.dart';

/// 個人フィルタ・接続設定（永続化）
class SettingsService extends ChangeNotifier {
  static const _kHost = 'ws_host';
  static const _kPort = 'ws_port';
  static const _kClientId = 'client_id';
  static const _kName = 'display_name';
  static const _kDemo = 'demo_mode';
  static const _kRoles = 'roles';
  static const _kRegs = 'register_ids';
  static const _kMinPri = 'min_priority';
  static const _kVibrate = 'vibrate';
  static const _kNotify = 'local_notify';

  String host = '192.168.1.10';
  int port = 8765;
  String clientId = '';
  String displayName = '';
  bool demoMode = false;
  List<String> roles = [];
  List<String> registerIds = [];
  int minPriority = 0;
  bool vibrate = true;
  bool localNotify = true;

  bool _loaded = false;
  bool get isLoaded => _loaded;

  Future<void> load() async {
    final p = await SharedPreferences.getInstance();
    host = p.getString(_kHost) ?? host;
    port = p.getInt(_kPort) ?? port;
    clientId = p.getString(_kClientId) ?? '';
    if (clientId.isEmpty) {
      clientId = const Uuid().v4().substring(0, 8);
      await p.setString(_kClientId, clientId);
    }
    displayName = p.getString(_kName) ?? '';
    demoMode = p.getBool(_kDemo) ?? false;
    roles = p.getStringList(_kRoles) ?? [];
    registerIds = p.getStringList(_kRegs) ?? [];
    minPriority = p.getInt(_kMinPri) ?? 0;
    vibrate = p.getBool(_kVibrate) ?? true;
    localNotify = p.getBool(_kNotify) ?? true;
    _loaded = true;
    notifyListeners();
  }

  Future<void> save() async {
    final p = await SharedPreferences.getInstance();
    await p.setString(_kHost, host);
    await p.setInt(_kPort, port);
    await p.setString(_kClientId, clientId);
    await p.setString(_kName, displayName);
    await p.setBool(_kDemo, demoMode);
    await p.setStringList(_kRoles, roles);
    await p.setStringList(_kRegs, registerIds);
    await p.setInt(_kMinPri, minPriority);
    await p.setBool(_kVibrate, vibrate);
    await p.setBool(_kNotify, localNotify);
    notifyListeners();
  }

  String get wsUrl => 'ws://$host:$port';

  Map<String, dynamic> toSubscribePayload() => {
        'type': 'subscribe',
        'client_id': clientId,
        'name': displayName.isEmpty ? 'staff-$clientId' : displayName,
        'demo_mode': demoMode,
        'roles': roles,
        'register_ids': registerIds,
        'min_priority': minPriority,
      };
}
