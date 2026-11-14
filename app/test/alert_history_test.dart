// event_id 重複排除（SeenEventCache）と履歴永続化（AlertHistoryStore）の
// 単体テスト＋WsService 経由の統合テスト。

import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:store_alert_app/models/alert_event.dart';
import 'package:store_alert_app/services/history_store.dart';
import 'package:store_alert_app/services/seen_event_cache.dart';
import 'package:store_alert_app/services/settings_service.dart';
import 'package:store_alert_app/services/ws_service.dart';

AlertEvent makeEvent(String id, {String title = 'テスト報知'}) => AlertEvent(
      eventId: id,
      ruleId: 'rule-1',
      ruleName: 'テストルール',
      priority: 60,
      title: title,
      message: 'メッセージ$id',
      timestamp: DateTime.fromMillisecondsSinceEpoch(1700000000123),
      registerId: 'reg-1',
      color: const Color(0xFFFF9500),
      icon: 'cash',
      context: const {'source': 'test'},
    );

String alertJson(String? eventId) => jsonEncode({
      'type': 'alert',
      if (eventId != null) 'event_id': eventId,
      'rule_id': 'rule-1',
      'rule_name': 'テストルール',
      'priority': 60,
      'title': 'テスト報知',
      'message': 'm',
      'timestamp': 1700000000,
      'register_id': 'reg-1',
      'color': '#FF9500',
      'icon': 'cash',
    });

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('SeenEventCache（event_id 重複排除）', () {
    test('初回は通り、同一 event_id の2回目は弾く', () {
      final cache = SeenEventCache();
      expect(cache.checkAndMark('evt-1'), isTrue);
      expect(cache.checkAndMark('evt-1'), isFalse);
      expect(cache.checkAndMark('evt-2'), isTrue);
      expect(cache.checkAndMark('evt-2'), isFalse);
    });

    test('event_id なし（空文字）は常に通り、記録もされない', () {
      final cache = SeenEventCache();
      expect(cache.checkAndMark(''), isTrue);
      expect(cache.checkAndMark(''), isTrue);
      expect(cache.length, 0);
    });

    test('上限超過で古い ID が捨てられ、再び通るようになる', () {
      final cache = SeenEventCache(capacity: 3);
      expect(cache.checkAndMark('a'), isTrue);
      expect(cache.checkAndMark('b'), isTrue);
      expect(cache.checkAndMark('c'), isTrue);
      // 上限内は重複として弾く
      expect(cache.checkAndMark('a'), isFalse);
      // 4件目で最も古い 'a' が捨てられる
      expect(cache.checkAndMark('d'), isTrue);
      expect(cache.length, 3);
      expect(cache.checkAndMark('d'), isFalse);
      // 捨てられた 'a' は新規として通る
      expect(cache.checkAndMark('a'), isTrue);
    });
  });

  group('AlertHistoryStore（履歴の保存・復元）', () {
    setUp(() {
      SharedPreferences.setMockInitialValues({});
    });

    test('encode → decode のラウンドトリップで内容が保持される', () {
      final events = [makeEvent('e1'), makeEvent('e2', title: '2件目')];
      final restored = AlertHistoryStore.decode(AlertHistoryStore.encode(events));
      expect(restored.length, 2);
      expect(restored[0].eventId, 'e1');
      expect(restored[0].title, 'テスト報知');
      expect(restored[0].priority, 60);
      expect(restored[0].timestamp.millisecondsSinceEpoch, 1700000000123);
      expect(restored[0].registerId, 'reg-1');
      expect(restored[0].color.toARGB32(), 0xFFFF9500);
      expect(restored[0].icon, 'cash');
      expect(restored[0].context['source'], 'test');
      expect(restored[1].eventId, 'e2');
      expect(restored[1].title, '2件目');
    });

    test('null・空・破損データは空リスト（起動を妨げない）', () {
      expect(AlertHistoryStore.decode(null), isEmpty);
      expect(AlertHistoryStore.decode(''), isEmpty);
      expect(AlertHistoryStore.decode('not-json{{{'), isEmpty);
      expect(AlertHistoryStore.decode('{"a":1}'), isEmpty);
      expect(AlertHistoryStore.decode('[1,2,3]'), isEmpty);
    });

    test('復元は上限100件で切り詰める', () {
      final events =
          List.generate(105, (i) => makeEvent('e$i'));
      final restored =
          AlertHistoryStore.decode(AlertHistoryStore.encode(events));
      expect(restored.length, AlertHistoryStore.maxStored);
      expect(restored.first.eventId, 'e0');
    });

    test('SharedPreferences への save → load ラウンドトリップ', () async {
      final events = [makeEvent('s1'), makeEvent('s2')];
      await AlertHistoryStore.save(events);
      final loaded = await AlertHistoryStore.load();
      expect(loaded.map((e) => e.eventId), ['s1', 's2']);
    });

    test('保存データが破損していても load は空で返る', () async {
      SharedPreferences.setMockInitialValues({
        AlertHistoryStore.storageKey: 'broken{{{',
      });
      expect(await AlertHistoryStore.load(), isEmpty);
    });
  });

  group('WsService（重複排除＋履歴永続化の統合）', () {
    setUp(() {
      SharedPreferences.setMockInitialValues({});
    });

    test('同じ event_id の再送は履歴に1件だけ入り、通知パルスも1回', () {
      final ws = WsService(SettingsService());
      addTearDown(ws.dispose);
      ws.debugHandleRawMessage(alertJson('evt-1'));
      ws.debugHandleRawMessage(alertJson('evt-1'));
      expect(ws.history.length, 1);
      expect(ws.pulseTick.value, 1);
    });

    test('event_id の無いアラートは従来どおり毎回処理する', () {
      final ws = WsService(SettingsService());
      addTearDown(ws.dispose);
      ws.debugHandleRawMessage(alertJson(null));
      ws.debugHandleRawMessage(alertJson(null));
      expect(ws.history.length, 2);
    });

    test('受信した履歴が保存され、再起動相当の復元で残る', () async {
      final ws1 = WsService(SettingsService());
      ws1.debugHandleRawMessage(alertJson('evt-9'));
      // 保存は非同期（ベストエフォート）のため完了を待つ
      await Future<void>.delayed(const Duration(milliseconds: 100));
      ws1.dispose();

      final ws2 = WsService(SettingsService());
      addTearDown(ws2.dispose);
      await ws2.loadHistory();
      expect(ws2.history.map((e) => e.eventId), ['evt-9']);
    });

    test('復元済みイベントの再送は再起動後でも重複処理しない', () async {
      SharedPreferences.setMockInitialValues({
        AlertHistoryStore.storageKey:
            AlertHistoryStore.encode([makeEvent('evt-old')]),
      });
      final ws = WsService(SettingsService());
      addTearDown(ws.dispose);
      await ws.loadHistory();
      expect(ws.history.length, 1);
      ws.debugHandleRawMessage(alertJson('evt-old'));
      expect(ws.history.length, 1);
    });
  });
}
