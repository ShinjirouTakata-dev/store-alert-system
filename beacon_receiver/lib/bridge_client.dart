import 'dart:convert';

import 'package:http/http.dart' as http;

import 'settings.dart';

/// ブリッジ（ble_receiver.py）への送信クライアント。
/// スキーマは DESIGN.md の ③-a ⇔ ③-b 定義に一致させる。
class BridgeClient {
  BridgeClient({http.Client? client}) : _client = client ?? http.Client();

  final http.Client _client;

  Map<String, dynamic> buildPayload(
    ReceiverSettings settings,
    List<Map<String, dynamic>> readings,
    DateTime now,
  ) {
    return {
      'receiver_id': settings.receiverId,
      'zone_id': settings.zoneId,
      'timestamp': now.millisecondsSinceEpoch / 1000.0,
      'readings': readings,
    };
  }

  /// 送信できたら true。失敗時は false を返し、呼び出し側が保持して再送する。
  Future<bool> postBatch(
    ReceiverSettings settings,
    List<Map<String, dynamic>> readings,
    DateTime now,
  ) async {
    try {
      final resp = await _client
          .post(
            Uri.parse(settings.bridgeUrl),
            headers: {
              'Content-Type': 'application/json',
              'Authorization': 'Bearer ${settings.token}',
            },
            body: jsonEncode(buildPayload(settings, readings, now)),
          )
          .timeout(const Duration(seconds: 8));
      return resp.statusCode == 200;
    } catch (_) {
      return false;
    }
  }
}
