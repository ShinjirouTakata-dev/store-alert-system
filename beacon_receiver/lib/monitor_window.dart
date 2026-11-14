/// 監視スケジュール（1日のうち監視してよい時間帯）。
///
/// 開始・終了は「0時からの分」で持ち、終了は 1440（=24:00・終日）
/// まで許す。初期値は 00:00〜24:00 の24時間（退社すればタグは電波
/// 範囲外に出るため、実質は自然に途絶で終了する）。店舗の運用に
/// 合わせて開始・終了を絞ると、その時間帯だけ自動で監視が
/// 開始・終了する。開始 > 終了 の日跨ぎ（夜間帯）にも対応する。
class MonitorWindow {
  const MonitorWindow({required this.startMin, required this.endMin});

  final int startMin;
  final int endMin;

  bool get isFullDay => startMin == 0 && endMin == 1440;

  bool contains(DateTime t) {
    if (isFullDay) return true;
    final m = t.hour * 60 + t.minute;
    if (startMin < endMin) return m >= startMin && m < endMin;
    if (startMin > endMin) return m >= startMin || m < endMin;
    return false; // 開始 == 終了 は無効な窓（監視しない）
  }

  static String format(int minutes) {
    if (minutes >= 1440) return '24:00';
    final h = (minutes ~/ 60).toString().padLeft(2, '0');
    final m = (minutes % 60).toString().padLeft(2, '0');
    return '$h:$m';
  }
}
