import 'package:beacon_receiver_app/settings_code.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  const uuid = '7D7B51DD-0C93-44FF-9EF2-1F6E130D4F44';

  group('QRペイロード', () {
    test('buildQrPayload → parse で往復できる', () {
      final payload = SettingsCode.buildQrPayload(
        uuid: uuid.toLowerCase(),
        bridgeUrl: 'http://192.168.1.10:8091/ble-scan',
        token: 'secret-token',
      );
      final code = SettingsCode.parse(payload);
      expect(code, isNotNull);
      expect(code!.uuid, uuid); // 大文字に正規化される
      expect(code.bridgeUrl, 'http://192.168.1.10:8091/ble-scan');
      expect(code.token, 'secret-token');
      expect(code.zoneId, isNull);
    });

    test('無関係な type の JSON は受け付けない', () {
      expect(SettingsCode.parse('{"type":"other","uuid":"$uuid"}'), isNull);
    });
  });

  group('UUID抽出（OCR・貼り付け向け）', () {
    test('そのままの UUID', () {
      expect(SettingsCode.extractUuid(uuid), uuid);
    });

    test('小文字でも大文字に正規化', () {
      expect(SettingsCode.extractUuid(uuid.toLowerCase()), uuid);
    });

    test('前後の文章に埋もれていても抽出できる', () {
      expect(SettingsCode.extractUuid('対象UUID: $uuid です'), uuid);
    });

    test('ハイフンなし32桁を整形する', () {
      expect(
        SettingsCode.extractUuid('7D7B51DD0C9344FF9EF21F6E130D4F44'),
        uuid,
      );
    });

    test('全角文字を半角化して読む', () {
      expect(SettingsCode.extractUuid('７Ｄ７Ｂ５１ＤＤ-０Ｃ９３-４４ＦＦ-９ＥＦ２-１Ｆ６Ｅ１３０Ｄ４Ｆ４４'), uuid);
    });

    test('OCR誤読 O→0 を救済する', () {
      // 0 が O に化けたケース
      expect(
        SettingsCode.extractUuid('7D7B51DD-OC93-44FF-9EF2-1F6E13OD4F44'),
        uuid,
      );
    });

    test('UUIDでない文字列は null', () {
      expect(SettingsCode.extractUuid('hello world'), isNull);
      expect(SettingsCode.parse(''), isNull);
      expect(SettingsCode.parse('ただのメモ'), isNull);
    });

    test('素のUUID文字列は parse でも読める', () {
      final code = SettingsCode.parse(uuid);
      expect(code?.uuid, uuid);
    });
  });
}
