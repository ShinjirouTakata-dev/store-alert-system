import 'dart:convert';

/// 設定のカメラ転記（QRコード／OCR）で読み取った内容。
///
/// 手入力の転記ミスを避けるため、受信機設定は QR コードを基本とし、
/// 紙に印刷された UUID を OCR で読む経路も用意する。どちらも
/// 最終的にはこのクラスに正規化してから設定へ適用する。
class SettingsCode {
  SettingsCode({this.uuid, this.bridgeUrl, this.token, this.zoneId, this.receiverId});

  String? uuid;
  String? bridgeUrl;
  String? token;
  String? zoneId;
  String? receiverId;

  bool get isEmpty =>
      uuid == null &&
      bridgeUrl == null &&
      token == null &&
      zoneId == null &&
      receiverId == null;

  static const _type = 'beacon_receiver_settings';

  /// QR 表示用の JSON ペイロードを作る（共有項目のみ）。
  /// zone_id / receiver_id は台ごとに異なるため含めない。
  static String buildQrPayload({
    required String uuid,
    required String bridgeUrl,
    required String token,
  }) {
    return jsonEncode({
      'type': _type,
      'v': 1,
      'uuid': normalizeUuid(uuid) ?? uuid,
      'bridge_url': bridgeUrl,
      'token': token,
    });
  }

  /// QR の中身・OCR の全文・貼り付け文字列のいずれかから設定を取り出す。
  /// 解釈できなければ null。
  static SettingsCode? parse(String raw) {
    final text = raw.trim();
    if (text.isEmpty) return null;
    if (text.startsWith('{')) {
      try {
        final map = jsonDecode(text);
        if (map is Map) {
          final type = map['type'];
          if (type != null && type != _type) return null;
          String? pick(List<String> keys) {
            for (final k in keys) {
              final v = map[k];
              if (v is String && v.trim().isNotEmpty) return v.trim();
            }
            return null;
          }

          final code = SettingsCode(
            uuid: pick(['uuid', 'target_uuid', 'targetUuid']),
            bridgeUrl: pick(['bridge_url', 'bridgeUrl', 'url']),
            token: pick(['token']),
            zoneId: pick(['zone_id', 'zoneId']),
            receiverId: pick(['receiver_id', 'receiverId']),
          );
          if (code.uuid != null) {
            code.uuid = normalizeUuid(code.uuid!) ?? code.uuid;
          }
          return code.isEmpty ? null : code;
        }
      } catch (_) {
        // JSON でなければ UUID 抽出にフォールバックする。
      }
    }
    final uuid = extractUuid(text);
    if (uuid != null) return SettingsCode(uuid: uuid);
    return null;
  }

  /// 任意のテキストから UUID を1つ抽出する（OCR の全文にも使う）。
  ///
  /// 正規化の配慮:
  /// - 全角英数字・全角ハイフンを半角化する
  /// - 小文字は大文字化する
  /// - ハイフンなし32桁の16進文字列も UUID に整形する
  /// - 通常の抽出に失敗した場合のみ、OCR の典型的な誤読
  ///   （O→0、I/L→1）を置換して再試行する
  static String? extractUuid(String text) {
    final half = _toHalfWidth(text).toUpperCase();
    final direct = _findUuid(half, substitute: false);
    if (direct != null) return direct;
    return _findUuid(half, substitute: true);
  }

  /// UUID 文字列を正規形（大文字・ハイフン付き）にする。不正なら null。
  static String? normalizeUuid(String raw) => extractUuid(raw);

  static String? _findUuid(String text, {required bool substitute}) {
    var s = text;
    if (substitute) {
      s = s.replaceAll('O', '0').replaceAll('I', '1').replaceAll('L', '1');
    }
    final hyphenated = RegExp(
      r'[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}',
    );
    final m1 = hyphenated.firstMatch(s);
    if (m1 != null) return m1.group(0);
    // ハイフンや空白が崩れた OCR 結果向け: 16進文字だけを拾って32桁を探す。
    final hexOnly = s.replaceAll(RegExp(r'[^0-9A-F]'), '');
    if (hexOnly.length >= 32) {
      for (var i = 0; i + 32 <= hexOnly.length; i++) {
        final cand = hexOnly.substring(i, i + 32);
        // 前後が16進文字で続く場合は誤検出の可能性が高いので避ける
        // （hexOnly は16進のみなので、ちょうど32桁のときだけ採用する）。
        if (hexOnly.length == 32) return _hyphenate(cand);
      }
    }
    return null;
  }

  static String _hyphenate(String hex32) =>
      '${hex32.substring(0, 8)}-${hex32.substring(8, 12)}-'
      '${hex32.substring(12, 16)}-${hex32.substring(16, 20)}-'
      '${hex32.substring(20)}';

  static String _toHalfWidth(String input) {
    final buf = StringBuffer();
    for (final rune in input.runes) {
      if (rune >= 0xFF01 && rune <= 0xFF5E) {
        buf.writeCharCode(rune - 0xFEE0);
      } else if (rune == 0x3000) {
        buf.write(' ');
      } else {
        buf.writeCharCode(rune);
      }
    }
    return buf.toString();
  }
}
