import 'package:beacon_receiver_app/settings.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('ReceiverSettings', () {
    test('自タグ設定とスキャン状態が保存・復元される', () async {
      SharedPreferences.setMockInitialValues({});
      final s = ReceiverSettings()
        ..ownTagMinor = 1007
        ..excludeOwnTag = false
        ..scanWasActive = true;
      await s.save();

      final loaded = ReceiverSettings();
      await loaded.load();
      expect(loaded.ownTagMinor, 1007);
      expect(loaded.excludeOwnTag, isFalse);
      expect(loaded.scanWasActive, isTrue);
    });

    test('自タグを未設定に戻すと復元時も null', () async {
      SharedPreferences.setMockInitialValues({});
      final s = ReceiverSettings()..ownTagMinor = 1007;
      await s.save();
      s.ownTagMinor = null;
      await s.save();

      final loaded = ReceiverSettings();
      await loaded.load();
      expect(loaded.ownTagMinor, isNull);
      // 既定値は除外ON
      expect(loaded.excludeOwnTag, isTrue);
    });
  });
}
