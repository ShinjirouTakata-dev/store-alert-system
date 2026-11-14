import 'dart:math';

/// 時計画面に表示する Muse シーンパターン。
class ScenePattern {
  /// 一意な ID（例: 'idle_1'）。
  final String id;

  /// GIF アセットパス（例: 'assets/scenes/idle.gif'）。
  final String asset;

  /// シーン下に表示するキャプション。
  final String caption;

  /// 表示対象の時間帯（0〜23時）。この集合に現在時を含むとき候補になる。
  final Set<int> bands;

  /// レア出現パターンか（rare ロール当選時のみ出る）。
  final bool rare;

  const ScenePattern({
    required this.id,
    required this.asset,
    required this.caption,
    required this.bands,
    this.rare = false,
  });
}

Set<int> _hours(int from, int to) => {for (var h = from; h <= to; h++) h};

final Set<int> _allHours = _hours(0, 23);

/// シーン定義: (シーン名, 時間帯, rare, キャプション列)。
/// 16シーン × キャプション違いで合計ちょうど100件になるよう配分している。
/// rare は star / music の各3件 = 6件。
final _sceneDefs = <(String, Set<int>, bool, List<String>)>[
  // 起床
  ('wake', {5, 6, 7, 8}, false, [
    'おはよう！',
    '目覚め中…',
    'あくび中…',
    '今日もがんばるぞ',
    '朝の準備中',
    '起きたてほやほや',
  ]),
  // 歯磨き（朝）
  ('teeth', {6, 7, 8, 9}, false, [
    '歯磨き中…',
    'シャカシャカ…',
    '朝の歯磨き中',
    '口の中さっぱり！',
    '磨き残しチェック中',
    '歯磨きは大事だよ',
  ]),
  // 食事（朝・昼・夕）
  ('eating', {7, 8, 12, 13, 18, 19}, false, [
    '朝ごはん中',
    'もぐもぐ…',
    '昼ごはん中',
    'おいしい顔してる',
    '夕ごはん中',
    'よく噛んで食べよう',
    'ごはんは元気のもと',
    '完食まであと少し',
  ]),
  // 掃除（朝と夕方前）
  ('cleaning', {8, 9, 10, 15, 16, 17}, false, [
    'お掃除中',
    'ピカピカに磨き中',
    '店内清掃中',
    'きれい好きなんだ',
    '床を拭き拭き…',
    '清潔がいちばん',
  ]),
  // 仕事（PC）
  ('work', {9, 10, 11, 12, 13, 14, 15, 16, 17, 18}, false, [
    'お仕事中',
    '集中モード',
    'パソコンと格闘中',
    '資料作成中',
    'テキパキ処理中',
    '会議の準備中',
    '今日も効率よく',
    'あと少しで一段落',
  ]),
  // メモ・記録
  ('notes', {9, 10, 11, 12, 13, 14, 15, 16, 17, 18}, false, [
    'メモをとってるよ',
    '記録中…',
    '大事なことを書き留め中',
    'ノートが進んでる',
    'あとで見返す用メモ',
    '忘れないように記録',
  ]),
  // ものづくり
  ('making', {10, 11, 12, 13, 14, 15, 16, 17}, false, [
    '何か作ってる…',
    '創作中',
    'ひらめき待ち',
    '試行錯誤中',
    'もうすぐ完成？',
    'ものづくりに夢中',
  ]),
  // 最新レジ SS-U1
  ('ssu1', {9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20}, false, [
    '最新レジ SS-U1 を操作中',
    'SS-U1 でお会計中',
    'セルフレジ案内中',
    'SS-U1 は快適だね',
    'お会計サポート中',
    'レジ操作はお手のもの',
    'SS-U1 の前で待機中',
  ]),
  // セルフPOS
  ('pos', {9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20}, false, [
    'セルフPOSを操作中',
    'お客様をサポート中',
    'スキャン中…',
    'POSの前で奮闘中',
    'お支払い案内中',
    'レジまわりを見守り中',
    'タッチ操作は得意だよ',
  ]),
  // レジ待ち
  ('queue', {9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20}, false, [
    'レジに並んでる…',
    '順番待ち中',
    '前の人を待ってるよ',
    '列が進むのを待機中',
    'もう少しで順番だ',
    '並ぶのもお仕事のうち',
  ]),
  // 読書（午前と夜）
  ('reading', {10, 11, 12, 19, 20, 21, 22}, false, [
    '読書中…',
    '本の世界に夢中',
    '静かに読んでるよ',
    '次のページが気になる',
    '知識を吸収中',
    '読書は心のごはん',
  ]),
  // 昼寝・睡眠（昼下がりと夜間）
  ('nap', {0, 1, 2, 3, 4, 5, 13, 14, 15, 22, 23}, false, [
    'お昼寝中…',
    'すやすや…',
    '夢の中だよ',
    '充電中…',
    '少しだけ休憩',
    '静かに寝てるよ',
    '夢でお仕事中？',
    '深い眠り…',
  ]),
  // 風呂（夜）
  ('bath', {20, 21, 22, 23}, false, [
    'お風呂中…',
    'いい湯だな〜',
    '湯船でリラックス',
    '今日の疲れを洗い流し中',
    'あたたまってるよ',
    '風呂上がりが楽しみ',
  ]),
  // 待機（全帯）
  ('idle', _allHours, false, [
    '待機中…',
    'のんびり待機中',
    'いつでも呼んでね',
    'お店を見守り中',
    'ぼーっと休憩中',
    '次の報知を待ってるよ',
    '平和な時間…',
    '見守りモード',
  ]),
  // レア: 星
  ('star', _allHours, true, [
    'レア出現！星を抱えた Muse',
    '今日はラッキーな日かも',
    '星に願いを…',
  ]),
  // レア: 音楽
  ('music', _allHours, true, [
    'レア出現！音楽にノってる Muse',
    '鼻歌まじりでご機嫌',
    'リズムに乗っちゃった',
  ]),
];

/// 全シーンパターン（ちょうど100件）。
final List<ScenePattern> kScenePatterns = _buildPatterns();

List<ScenePattern> _buildPatterns() {
  final out = <ScenePattern>[];
  for (final (scene, bands, rare, captions) in _sceneDefs) {
    for (var i = 0; i < captions.length; i++) {
      out.add(ScenePattern(
        id: '${scene}_${i + 1}',
        asset: 'assets/scenes/$scene.gif',
        caption: captions[i],
        bands: bands,
        rare: rare,
      ));
    }
  }
  return out;
}

/// 時計画面のシーン抽選ロジック（純粋・テスト可能）。
class SceneScheduler {
  SceneScheduler._();

  /// レア出現ロールの当選確率。
  static const double rareChance = 0.04;

  /// 現在時刻に合うパターンを1件選ぶ。
  ///
  /// 1. 確率 [rareChance] でレアロール。当選し、レアパターンがあれば
  ///    その中から選ぶ。
  /// 2. 外れたら、bands に now.hour を含む通常パターンから選ぶ。
  /// いずれも [recentIds]（直近表示）に含まれる id は除外するが、
  /// 除外後に候補が空になる場合は recent を無視して選ぶ。
  static ScenePattern pick(
    DateTime now,
    Random rng, {
    Set<String> recentIds = const {},
  }) {
    List<ScenePattern> pool;
    if (rng.nextDouble() < rareChance) {
      pool = kScenePatterns.where((p) => p.rare).toList();
      if (pool.isEmpty) pool = kScenePatterns;
    } else {
      pool = kScenePatterns
          .where((p) => !p.rare && p.bands.contains(now.hour))
          .toList();
      if (pool.isEmpty) {
        // idle が全帯をカバーするので通常は起きない。保険のフォールバック。
        pool = kScenePatterns.where((p) => !p.rare).toList();
      }
    }
    var candidates = pool.where((p) => !recentIds.contains(p.id)).toList();
    if (candidates.isEmpty) candidates = pool;
    return candidates[rng.nextInt(candidates.length)];
  }
}
