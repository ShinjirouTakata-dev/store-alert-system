import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:flutter/foundation.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import '../models/alert_event.dart';
import 'settings_service.dart';

enum ConnectionState { disconnected, connecting, connected, error }

/// 中継サーバ AppHub との WebSocket 接続を管理
class WsService extends ChangeNotifier {
  final SettingsService settings;

  WebSocketChannel? _channel;
  StreamSubscription? _sub;
  Timer? _reconnectTimer;
  Timer? _pingTimer;

  /// 再接続の連続失敗回数（接続成功でリセット）
  int _reconnectAttempts = 0;
  final Random _random = Random();

  /// 再接続バックオフ: 初回 1 秒 → 2,4,8,16 秒 → 最大 30 秒
  static const int reconnectBaseMs = 1000;
  static const int reconnectMaxMs = 30000;

  /// ジッター上限（ミリ秒）。再接続の集中（サンダリングハード）を避ける
  static const int reconnectJitterMs = 500;

  /// 試行回数から再接続までの待ち時間を決める純粋関数（テスト可能）。
  /// [jitterMs] は 0..reconnectJitterMs の乱数を呼び出し側が渡す。
  static Duration reconnectDelayForAttempt(int attempt, {int jitterMs = 0}) {
    final shift = attempt.clamp(0, 10);
    final base = reconnectBaseMs << shift;
    final capped = base > reconnectMaxMs ? reconnectMaxMs : base;
    return Duration(milliseconds: capped + jitterMs);
  }

  ConnectionState state = ConnectionState.disconnected;
  String? lastError;
  final List<AlertEvent> history = [];
  AlertEvent? latestAlert;
  DateTime? lastAlertAt;

  /// ライブ画面のパルス演出用
  final ValueNotifier<int> pulseTick = ValueNotifier(0);

  static const int maxHistory = 100;

  WsService(this.settings);

  bool get isConnected => state == ConnectionState.connected;

  Future<void> connect() async {
    await disconnect();
    state = ConnectionState.connecting;
    lastError = null;
    notifyListeners();

    try {
      final uri = Uri.parse(settings.wsUrl);
      _channel = WebSocketChannel.connect(uri);
      await _channel!.ready.timeout(const Duration(seconds: 8));

      _sub = _channel!.stream.listen(
        _onMessage,
        onError: (e) {
          lastError = e.toString();
          _setState(ConnectionState.error);
          _scheduleReconnect();
        },
        onDone: () {
          _setState(ConnectionState.disconnected);
          _scheduleReconnect();
        },
        cancelOnError: true,
      );

      // subscribe
      _send(settings.toSubscribePayload());
      _reconnectAttempts = 0; // 接続成功でバックオフをリセット
      _setState(ConnectionState.connected);
      _startPing();
    } catch (e) {
      lastError = e.toString();
      _setState(ConnectionState.error);
      _scheduleReconnect();
    }
  }

  Future<void> disconnect() async {
    _reconnectTimer?.cancel();
    _pingTimer?.cancel();
    await _sub?.cancel();
    _sub = null;
    try {
      await _channel?.sink.close();
    } catch (_) {}
    _channel = null;
    if (state != ConnectionState.disconnected) {
      _setState(ConnectionState.disconnected);
    }
  }

  /// 設定変更後に再購読
  void resubscribe() {
    if (isConnected) {
      _send(settings.toSubscribePayload());
    }
  }

  void _onMessage(dynamic raw) {
    try {
      final data = jsonDecode(raw as String) as Map<String, dynamic>;
      final type = data['type'] as String?;
      if (type == 'alert') {
        final event = AlertEvent.fromJson(data);
        _pushAlert(event);
      } else if (type == 'welcome' || type == 'subscribed' || type == 'pong') {
        // ignore / optional log
      } else if (type == 'error') {
        lastError = data['message']?.toString();
        notifyListeners();
      }
    } catch (e) {
      debugPrint('WS parse error: $e');
    }
  }

  void _pushAlert(AlertEvent event) {
    latestAlert = event;
    lastAlertAt = DateTime.now();
    history.insert(0, event);
    if (history.length > maxHistory) {
      history.removeRange(maxHistory, history.length);
    }
    pulseTick.value++;
    notifyListeners();
  }

  /// デモ用：ローカルで疑似アラートを発生
  void injectDemoAlert({
    String title = 'デモアラート',
    String message = '展示用のテスト通知です',
    int priority = 50,
    String color = '#FF3B30',
    String? registerId,
  }) {
    final event = AlertEvent(
      eventId: 'demo-${DateTime.now().millisecondsSinceEpoch}',
      ruleId: 'demo',
      ruleName: 'デモ',
      priority: priority,
      title: title,
      message: message,
      timestamp: DateTime.now(),
      registerId: registerId,
      color: AlertEvent.fromJson({'color': color}).color,
      icon: 'alert',
    );
    _pushAlert(event);
  }

  void _send(Map<String, dynamic> payload) {
    try {
      _channel?.sink.add(jsonEncode(payload));
    } catch (e) {
      debugPrint('WS send error: $e');
    }
  }

  void _startPing() {
    _pingTimer?.cancel();
    _pingTimer = Timer.periodic(const Duration(seconds: 25), (_) {
      if (isConnected) _send({'type': 'ping'});
    });
  }

  void _scheduleReconnect() {
    _reconnectTimer?.cancel();
    // 指数バックオフ + ジッター（固定3秒は廃止）。
    // サーバ再起動時に全端末が同時に再接続するのを防ぐ。
    final delay = reconnectDelayForAttempt(
      _reconnectAttempts,
      jitterMs: _random.nextInt(reconnectJitterMs + 1),
    );
    _reconnectAttempts++;
    debugPrint(
      'WS reconnect in ${delay.inMilliseconds}ms (attempt $_reconnectAttempts)',
    );
    _reconnectTimer = Timer(delay, () {
      if (state != ConnectionState.connected) {
        connect();
      }
    });
  }

  void _setState(ConnectionState s) {
    state = s;
    notifyListeners();
  }

  @override
  void dispose() {
    disconnect();
    pulseTick.dispose();
    super.dispose();
  }
}
