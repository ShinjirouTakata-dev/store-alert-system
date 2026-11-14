// store_alert_app のスモークテスト＋純粋ロジックの単体テスト。
//
// 旧デフォルトのカウンタテスト（存在しない MyApp を参照してコンパイル
// エラーになっていた）を実アプリ向けに差し替えたもの。

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

import 'package:store_alert_app/main.dart';
import 'package:store_alert_app/services/notification_service.dart';
import 'package:store_alert_app/services/settings_service.dart';
import 'package:store_alert_app/services/ws_service.dart';

void main() {
  testWidgets('StoreAlertApp smoke: 3タブのシェルが表示される',
      (WidgetTester tester) async {
    final settings = SettingsService();
    final ws = WsService(settings);
    addTearDown(ws.dispose);

    await tester.pumpWidget(
      MultiProvider(
        providers: [
          ChangeNotifierProvider.value(value: settings),
          ChangeNotifierProvider.value(value: ws),
        ],
        child: const StoreAlertApp(),
      ),
    );
    await tester.pump();

    expect(find.byType(StoreAlertApp), findsOneWidget);
    expect(find.byType(NavigationBar), findsOneWidget);
    expect(find.text('ライブ'), findsOneWidget);
    expect(find.text('履歴'), findsOneWidget);
    expect(find.text('設定'), findsOneWidget);
  });

  group('WsService 再接続バックオフ', () {
    test('指数バックオフ（1,2,4,8,16秒）と上限30秒', () {
      expect(
        WsService.reconnectDelayForAttempt(0),
        const Duration(seconds: 1),
      );
      expect(
        WsService.reconnectDelayForAttempt(1),
        const Duration(seconds: 2),
      );
      expect(
        WsService.reconnectDelayForAttempt(2),
        const Duration(seconds: 4),
      );
      expect(
        WsService.reconnectDelayForAttempt(3),
        const Duration(seconds: 8),
      );
      expect(
        WsService.reconnectDelayForAttempt(4),
        const Duration(seconds: 16),
      );
      expect(
        WsService.reconnectDelayForAttempt(5),
        const Duration(seconds: 30),
      );
      expect(
        WsService.reconnectDelayForAttempt(20),
        const Duration(seconds: 30),
      );
    });

    test('ジッターが加算される', () {
      expect(
        WsService.reconnectDelayForAttempt(0, jitterMs: 250),
        const Duration(milliseconds: 1250),
      );
    });
  });

  group('AlertBands（通知の優先度帯）', () {
    test('境界値: 80以上=緊急 / 40以上=注意 / それ未満=通常', () {
      expect(AlertBands.of(100), AlertBand.emergency);
      expect(AlertBands.of(80), AlertBand.emergency);
      expect(AlertBands.of(79), AlertBand.warning);
      expect(AlertBands.of(40), AlertBand.warning);
      expect(AlertBands.of(39), AlertBand.normal);
      expect(AlertBands.of(0), AlertBand.normal);
    });

    test('帯ラベル: 緊急と注意のみ付与', () {
      expect(AlertBands.labelFor(AlertBand.emergency), '【緊急】');
      expect(AlertBands.labelFor(AlertBand.warning), '【注意】');
      expect(AlertBands.labelFor(AlertBand.normal), isNull);
    });

    test('帯カラー: 帯ごとに異なる', () {
      final colors = AlertBand.values.map(AlertBands.colorFor).toSet();
      expect(colors.length, AlertBand.values.length);
    });
  });
}
