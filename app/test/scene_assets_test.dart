import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:store_alert_app/services/scene_scheduler.dart';

/// 全 SceneDef に対応する GIF が実在することを保証する。
/// （flutter test のカレントディレクトリはパッケージルート）
void main() {
  test('全シーンの GIF ファイルが存在する', () {
    final missing = <String>[];
    for (final d in kSceneDefs) {
      if (!File(d.asset).existsSync()) missing.add(d.asset);
    }
    expect(missing, isEmpty, reason: '不足: $missing');
  });

  test('GIF はすべて 240x240 か 200x200 の GIF89a', () {
    for (final d in kSceneDefs) {
      final f = File(d.asset);
      final bytes = f.readAsBytesSync();
      // GIF ヘッダ: 'GIF89a' + 幅・高さ (little endian)
      expect(String.fromCharCodes(bytes.sublist(0, 6)), 'GIF89a',
          reason: d.asset);
      final w = bytes[6] | (bytes[7] << 8);
      final h = bytes[8] | (bytes[9] << 8);
      expect((w == 240 && h == 240) || (w == 200 && h == 200), isTrue,
          reason: '${d.asset} は ${w}x$h');
    }
  });
}
