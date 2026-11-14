import 'package:shared_preferences/shared_preferences.dart';

/// 受信機の設定（設定画面で編集し端末に保持する）。
class ReceiverSettings {
  ReceiverSettings({
    this.zoneId = 'entrance',
    this.receiverId = 'rx-entrance-01',
    this.bridgeUrl = 'http://192.168.1.10:8091/ble-scan',
    this.token = '',
    this.targetUuid = '',
  });

  /// この受信機が担当するゾーン。
  String zoneId;

  /// 受信機の識別子。
  String receiverId;

  /// ブリッジ（ble_receiver.py）の送信先URL。
  String bridgeUrl;

  /// ブリッジの認証トークン。
  String token;

  /// スキャン対象の iBeacon UUID（空なら全て対象）。
  String targetUuid;

  /// 前回終了時にスキャン中だったか。再起動・プロセス再生成後に
  /// アプリを開いた際の自動再開判定に使う。
  bool scanWasActive = false;

  /// 自分が携帯しているタグの Minor（任意）。
  /// 受信機を従業員携帯にする場合、その端末は自分のタグを常時最強で
  /// 受信し続け、自タグのゾーン判定を歪める。設定がある場合は
  /// 自分のタグをアップロード対象から外す（下記フラグ）。
  int? ownTagMinor;

  /// 自分のタグを送信対象から除外するか（既定で除外する）。
  bool excludeOwnTag = true;

  static const _kZone = 'zone_id';
  static const _kReceiver = 'receiver_id';
  static const _kUrl = 'bridge_url';
  static const _kToken = 'bridge_token';
  static const _kUuid = 'target_uuid';
  static const _kScanActive = 'scan_was_active';
  static const _kOwnMinor = 'own_tag_minor';
  static const _kExcludeOwn = 'exclude_own_tag';

  Future<void> load() async {
    final prefs = await SharedPreferences.getInstance();
    zoneId = prefs.getString(_kZone) ?? zoneId;
    receiverId = prefs.getString(_kReceiver) ?? receiverId;
    bridgeUrl = prefs.getString(_kUrl) ?? bridgeUrl;
    token = prefs.getString(_kToken) ?? token;
    targetUuid = prefs.getString(_kUuid) ?? targetUuid;
    scanWasActive = prefs.getBool(_kScanActive) ?? scanWasActive;
    ownTagMinor = prefs.getInt(_kOwnMinor) ?? ownTagMinor;
    excludeOwnTag = prefs.getBool(_kExcludeOwn) ?? excludeOwnTag;
  }

  Future<void> save() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kZone, zoneId);
    await prefs.setString(_kReceiver, receiverId);
    await prefs.setString(_kUrl, bridgeUrl);
    await prefs.setString(_kToken, token);
    await prefs.setString(_kUuid, targetUuid);
    await prefs.setBool(_kScanActive, scanWasActive);
    final minor = ownTagMinor;
    if (minor == null) {
      await prefs.remove(_kOwnMinor);
    } else {
      await prefs.setInt(_kOwnMinor, minor);
    }
    await prefs.setBool(_kExcludeOwn, excludeOwnTag);
  }
}
