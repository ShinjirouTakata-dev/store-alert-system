// bands に共有の final セットを使うため const 化できない定義が混ざる。
// ignore_for_file: prefer_const_constructors
import 'dart:math';

import 'japanese_calendar.dart';

/// 季節（季節プールの判定用）。気象庁式の3か月区分。
enum Season { spring, summer, autumn, winter }

Season seasonOf(DateTime d) {
  if (d.month >= 3 && d.month <= 5) return Season.spring;
  if (d.month >= 6 && d.month <= 8) return Season.summer;
  if (d.month >= 9 && d.month <= 11) return Season.autumn;
  return Season.winter;
}

/// 「その日だけ」条件。
class SpecialRule {
  final bool Function(DateTime) _test;
  final String label;
  const SpecialRule._(this._test, this.label);

  /// 毎年決まった月日（例: 節分 2/3）。
  factory SpecialRule.fixed(int month, int day) => SpecialRule._(
      (d) => d.month == month && d.day == day, 'fixed $month/$day');

  /// 期間（年をまたがない範囲。例: おせち 1/1〜1/3）。
  factory SpecialRule.range(int m1, int d1, int m2, int d2) {
    int key(DateTime d) => d.month * 100 + d.day;
    final from = m1 * 100 + d1;
    final to = m2 * 100 + d2;
    return SpecialRule._(
        (d) => key(d) >= from && key(d) <= to, 'range $m1/$d1-$m2/$d2');
  }

  /// 第n週の決まった曜日（例: 成人の日 = 1月第2月曜）。
  /// [weekday] は DateTime.monday 等（月=1〜日=7）。
  factory SpecialRule.nthWeekday(int month, int weekday, int n) =>
      SpecialRule._(
          (d) =>
              d.month == month &&
              d.weekday == weekday &&
              ((d.day - 1) ~/ 7) + 1 == n,
          'nthWeekday $month w$weekday #$n');

  /// 旧暦の月日（例: お月見 = 旧暦8/15）。
  factory SpecialRule.lunar(int month, int day) => SpecialRule._((d) {
        final l = JapaneseCalendar.lunarFromSolar(d);
        return l != null && l.month == month && l.day == day;
      }, 'lunar $month/$day');

  bool matches(DateTime date) => _test(date);
}

/// シーン定義。1シーン = 1 GIF。
class SceneDef {
  final String name;
  final Set<int> bands;
  final Season? season;
  final SpecialRule? special;
  final bool rare;
  final List<String> captions;

  const SceneDef(
    this.name, {
    required this.bands,
    this.season,
    this.special,
    this.rare = false,
    required this.captions,
  });

  String get asset => 'assets/scenes/$name.gif';
  bool get isSpecial => special != null;
}

/// 時計画面に表示する Muse シーンパターン（シーン×キャプション）。
class ScenePattern {
  final String id;
  final String scene;
  final String asset;
  final String caption;
  final Set<int> bands;
  final Season? season;
  final SpecialRule? special;
  final bool rare;

  const ScenePattern({
    required this.id,
    required this.scene,
    required this.asset,
    required this.caption,
    required this.bands,
    this.season,
    this.special,
    this.rare = false,
  });

  bool get isSpecial => special != null;
}

Set<int> _hours(int from, int to) => {for (var h = from; h <= to; h++) h};

final Set<int> _allHours = _hours(0, 23);
final Set<int> _day = _hours(7, 20);
final Set<int> _store = _hours(8, 20);
final Set<int> _shop = _hours(9, 20);

/// 全シーン定義。
final List<SceneDef> kSceneDefs = [
  // ===== 既存シーン（日常・店舗） =====
  SceneDef('wake', bands: {5, 6, 7, 8}, captions: [
    'おはよう！',
    '目覚め中…',
    'あくび中…',
    '今日もがんばるぞ',
    '朝の準備中',
    '起きたてほやほや',
  ]),
  SceneDef('teeth', bands: {6, 7, 8, 9}, captions: [
    '歯磨き中…',
    'シャカシャカ…',
    '朝の歯磨き中',
    '口の中さっぱり！',
    '磨き残しチェック中',
    '歯磨きは大事だよ',
  ]),
  SceneDef('eating', bands: {7, 8, 12, 13, 18, 19}, captions: [
    '朝ごはん中',
    'もぐもぐ…',
    '昼ごはん中',
    'おいしい顔してる',
    '夕ごはん中',
    'よく噛んで食べよう',
    'ごはんは元気のもと',
    '完食まであと少し',
  ]),
  SceneDef('cleaning', bands: {8, 9, 10, 15, 16, 17}, captions: [
    'お掃除中',
    'ピカピカに磨き中',
    '店内清掃中',
    'きれい好きなんだ',
    '床を拭き拭き…',
    '清潔がいちばん',
  ]),
  SceneDef('work', bands: _hours(9, 18), captions: [
    'お仕事中',
    '集中モード',
    'パソコンと格闘中',
    '資料作成中',
    'テキパキ処理中',
    '会議の準備中',
    '今日も効率よく',
    'あと少しで一段落',
  ]),
  SceneDef('notes', bands: _hours(9, 18), captions: [
    'メモをとってるよ',
    '記録中…',
    '大事なことを書き留め中',
    'ノートが進んでる',
    'あとで見返す用メモ',
    '忘れないように記録',
  ]),
  SceneDef('making', bands: _hours(10, 17), captions: [
    '何か作ってる…',
    '創作中',
    'ひらめき待ち',
    '試行錯誤中',
    'もうすぐ完成？',
    'ものづくりに夢中',
  ]),
  SceneDef('ssu1', bands: _hours(9, 20), captions: [
    '最新レジ SS-U1 を操作中',
    'SS-U1 でお会計中',
    'セルフレジ案内中',
    'SS-U1 は快適だね',
    'お会計サポート中',
    'レジ操作はお手のもの',
    'SS-U1 の前で待機中',
  ]),
  SceneDef('pos', bands: _hours(9, 20), captions: [
    'セルフPOSを操作中',
    'お客様をサポート中',
    'スキャン中…',
    'POSの前で奮闘中',
    'お支払い案内中',
    'レジまわりを見守り中',
    'タッチ操作は得意だよ',
  ]),
  SceneDef('queue', bands: _hours(9, 20), captions: [
    'レジに並んでる…',
    '順番待ち中',
    '前の人を待ってるよ',
    '列が進むのを待機中',
    'もう少しで順番だ',
    '並ぶのもお仕事のうち',
  ]),
  SceneDef('reading', bands: {10, 11, 12, 19, 20, 21, 22}, captions: [
    '読書中…',
    '本の世界に夢中',
    '静かに読んでるよ',
    '次のページが気になる',
    '知識を吸収中',
    '読書は心のごはん',
  ]),
  SceneDef('nap', bands: {0, 1, 2, 3, 4, 5, 13, 14, 15, 22, 23}, captions: [
    'お昼寝中…',
    'すやすや…',
    '夢の中だよ',
    '充電中…',
    '少しだけ休憩',
    '静かに寝てるよ',
    '夢でお仕事中？',
    '深い眠り…',
  ]),
  SceneDef('bath', bands: {20, 21, 22, 23}, captions: [
    'お風呂中…',
    'いい湯だな〜',
    '湯船でリラックス',
    '今日の疲れを洗い流し中',
    'あたたまってるよ',
    '風呂上がりが楽しみ',
  ]),
  SceneDef('idle', bands: _allHours, captions: [
    '待機中…',
    'のんびり待機中',
    'いつでも呼んでね',
    'お店を見守り中',
    'ぼーっと休憩中',
    '次の報知を待ってるよ',
    '平和な時間…',
    '見守りモード',
  ]),
  SceneDef('star', bands: _allHours, rare: true, captions: [
    'レア出現！星を抱えた Muse',
    '今日はラッキーな日かも',
    '星に願いを…',
  ]),
  SceneDef('music', bands: _allHours, rare: true, captions: [
    'レア出現！音楽にノってる Muse',
    '鼻歌まじりでご機嫌',
    'リズムに乗っちゃった',
  ]),

  // ===== フラッグシップ =====
  SceneDef('fireworks', bands: _hours(18, 22), season: Season.summer,
      captions: ['花火大会！', '夜空に大輪の花']),
  SceneDef('joya', bands: _hours(20, 23), special: SpecialRule.fixed(12, 31),
      captions: ['除夜の鐘…', '一年の締めくくり']),
  SceneDef('beach', bands: _hours(9, 17), season: Season.summer,
      captions: ['海水浴！', '波と遊ぼう']),
  SceneDef('hanami', bands: _hours(9, 17), season: Season.spring,
      captions: ['お花見中', '桜が満開！']),
  SceneDef('sunrise', bands: _hours(5, 9), special: SpecialRule.fixed(1, 1),
      captions: ['初日の出！', 'あけましておめでとう']),
  SceneDef('bonodori',
      bands: _hours(17, 21),
      special: SpecialRule.range(8, 13, 8, 16),
      captions: ['盆踊り！', '提灯がきれい']),

  // ===== その日だけ・行事 =====
  SceneDef('osechi', bands: _day, special: SpecialRule.range(1, 1, 1, 3),
      captions: ['おせち料理！', 'お正月気分']),
  SceneDef('hatsuuri', bands: _shop, special: SpecialRule.range(1, 2, 1, 3),
      captions: ['初売り！福袋ゲット', '新春セール開催中']),
  SceneDef('kagami_mochi',
      bands: _day, special: SpecialRule.range(1, 1, 1, 11),
      captions: ['鏡餅の横でまったり', 'お正月の守り神']),
  SceneDef('seijin',
      bands: _day,
      special: SpecialRule.nthWeekday(1, DateTime.monday, 2),
      captions: ['祝・成人の日', '新成人のみなさんおめでとう']),
  SceneDef('setsubun', bands: _day, special: SpecialRule.fixed(2, 3),
      captions: ['鬼は外！福は内！', '豆まき中']),
  SceneDef('ehomaki', bands: _day, special: SpecialRule.fixed(2, 3),
      captions: ['恵方巻にかぶりつき！', '今年の恵方を向いて…']),
  SceneDef('valentine', bands: _day, special: SpecialRule.fixed(2, 14),
      captions: ['チョコ作り中', 'バレンタインデー']),
  SceneDef('hinamatsuri', bands: _day, special: SpecialRule.fixed(3, 3),
      captions: ['ひな祭り', 'お雛様と一緒に']),
  SceneDef('shunbun', bands: _day, special: SpecialRule.range(3, 20, 3, 21),
      captions: ['春分の日・ぼた餅', 'お彼岸です']),
  SceneDef('nyuugaku', bands: _day, special: SpecialRule.range(4, 1, 4, 10),
      captions: ['入学おめでとう！', 'ピカピカの一年生']),
  SceneDef('koinobori', bands: _day, special: SpecialRule.fixed(5, 5),
      captions: ['鯉のぼりが泳いでる', 'こどもの日']),
  SceneDef('kashiwa', bands: _day, special: SpecialRule.fixed(5, 5),
      captions: ['柏餅もぐもぐ', '端午の節句']),
  SceneDef('hahanohi',
      bands: _day,
      special: SpecialRule.nthWeekday(5, DateTime.sunday, 2),
      captions: ['母の日・ありがとう', 'カーネーションをどうぞ']),
  SceneDef('chichinohi',
      bands: _day,
      special: SpecialRule.nthWeekday(6, DateTime.sunday, 3),
      captions: ['父の日・ありがとう', 'プレゼントを渡そう']),
  SceneDef('tanabata', bands: _day, special: SpecialRule.fixed(7, 7),
      captions: ['七夕・短冊に願いを', '星に願いを…']),
  SceneDef('doyo', bands: _day, special: SpecialRule.range(7, 20, 8, 5),
      captions: ['土用の丑の日・うなぎ！', 'スタミナ満点']),
  SceneDef('keirou',
      bands: _day,
      special: SpecialRule.nthWeekday(9, DateTime.monday, 3),
      captions: ['敬老の日', 'いつもありがとう']),
  SceneDef('shubun', bands: _day, special: SpecialRule.range(9, 22, 9, 23),
      captions: ['秋分の日・おはぎ', 'お彼岸です']),
  SceneDef('tsukimi', bands: _hours(17, 22), special: SpecialRule.lunar(8, 15),
      captions: ['お月見・名月', '月見団子おいしい']),
  SceneDef('halloween', bands: _day, special: SpecialRule.fixed(10, 31),
      captions: ['ハッピーハロウィン！', 'トリック・オア・トリート']),
  SceneDef('shichigosan', bands: _day, special: SpecialRule.fixed(11, 15),
      captions: ['七五三おめでとう', '千歳飴ゲット']),
  SceneDef('touji', bands: _hours(16, 22),
      special: SpecialRule.range(12, 21, 12, 22),
      captions: ['冬至・柚子湯であったか', '一陽来復']),
  SceneDef('christmas',
      bands: _day, special: SpecialRule.range(12, 24, 12, 25),
      captions: ['メリークリスマス！', 'サンタさん来るかな']),
  SceneDef('toshikoshi', bands: _hours(17, 23),
      special: SpecialRule.fixed(12, 31),
      captions: ['年越しそば中', '今年もおつかれさま']),

  // ===== 季節プール: 春 =====
  SceneDef('nanohana', bands: _day, season: Season.spring,
      captions: ['菜の花畑！', '春の香り']),
  SceneDef('tulip', bands: _day, season: Season.spring,
      captions: ['チューリップ畑', '色とりどりの花']),
  SceneDef('picnic', bands: _hours(10, 16), season: Season.spring,
      captions: ['ピクニック日和', 'お弁当おいしい']),
  SceneDef('shiohigari', bands: _hours(9, 16), season: Season.spring,
      captions: ['潮干狩り中', '貝が採れた！']),
  SceneDef('takenoko', bands: _day, season: Season.spring,
      captions: ['筍掘り！', '春の味覚ゲット']),
  SceneDef('shincha', bands: _day, season: Season.spring,
      captions: ['新茶摘み', 'お茶の香り']),
  SceneDef('gw', bands: _day, season: Season.spring,
      captions: ['ドライブ中', 'ゴールデンウィーク！']),
  SceneDef('ichigogari', bands: _day, season: Season.spring,
      captions: ['いちご狩り！', '真っ赤なイチゴ']),
  SceneDef('sakuramochi', bands: _day, season: Season.spring,
      captions: ['桜餅で一息', '春のおやつ']),

  // ===== 季節プール: 夏 =====
  SceneDef('ajisai', bands: _day, season: Season.summer,
      captions: ['紫陽花と雨の日', '梅雨の楽しみ']),
  SceneDef('amayadori', bands: _day, season: Season.summer,
      captions: ['雨宿り中…', '雨が止むまで']),
  SceneDef('kakigori', bands: _day, season: Season.summer,
      captions: ['かき氷！頭キーン', '夏の味']),
  SceneDef('nagashi_somen', bands: _day, season: Season.summer,
      captions: ['流しそうめんキャッチ！', 'つるっとおいしい']),
  SceneDef('asagao', bands: {6, 7, 8, 9}, season: Season.summer,
      captions: ['朝顔に水やり', '夏の朝']),
  SceneDef('himawari', bands: _day, season: Season.summer,
      captions: ['ひまわり畑！', '夏本番']),
  SceneDef('pool', bands: _hours(9, 17), season: Season.summer,
      captions: ['プールでぷかぷか', '水遊び楽しい']),
  SceneDef('bbq', bands: _day, season: Season.summer,
      captions: ['バーベキュー！', '焼けたかな？']),
  SceneDef('camp', bands: {17, 18, 19, 20, 21, 22, 23}, season: Season.summer,
      captions: ['キャンプの夜', '焚き火であったか']),
  SceneDef('matsuri', bands: _hours(16, 22), season: Season.summer,
      captions: ['夏祭り！', '屋台をまわり中']),
  SceneDef('suika', bands: _day, season: Season.summer,
      captions: ['スイカ割り！', 'スイカおいしい']),
  SceneDef('ice', bands: _day, season: Season.summer,
      captions: ['ソフトクリーム！', '冷たくておいしい']),
  SceneDef('senpuki', bands: _day, season: Season.summer,
      captions: ['扇風機で涼み中', 'あ〜涼しい']),
  SceneDef('fuurin', bands: _day, season: Season.summer,
      captions: ['風鈴の音…', '涼しい音色']),
  SceneDef('radio_taiso', bands: {6, 7, 8}, season: Season.summer,
      captions: ['ラジオ体操！', '朝から元気']),
  SceneDef('katorisenko', bands: _hours(16, 20), season: Season.summer,
      captions: ['蚊取り線香と夕涼み', '夏の夕方']),

  // ===== 季節プール: 秋 =====
  SceneDef('momiji', bands: _day, season: Season.autumn,
      captions: ['紅葉狩り', '真っ赤なもみじ']),
  SceneDef('kurihiroi', bands: _day, season: Season.autumn,
      captions: ['栗拾い中', '秋の実り']),
  SceneDef('yakiimo', bands: _day, season: Season.autumn,
      captions: ['焼き芋ほくほく', 'ふうふう…あつい']),
  SceneDef('sanma', bands: _hours(16, 20), season: Season.autumn,
      captions: ['サンマを焼いてる', '秋の味覚']),
  SceneDef('shinmai', bands: _day, season: Season.autumn,
      captions: ['新米おにぎり！', '実りの秋']),
  SceneDef('undokai', bands: _day, season: Season.autumn,
      captions: ['運動会・全力疾走！', 'がんばれー！']),
  SceneDef('kansha', bands: _shop, season: Season.autumn,
      captions: ['感謝祭セール開催中', 'お買い得がいっぱい']),
  SceneDef('hoshigaki', bands: _day, season: Season.autumn,
      captions: ['干し柿できたかな', '軒先の秋']),
  SceneDef('ochiba', bands: _day, season: Season.autumn,
      captions: ['落ち葉掃き中', 'イチョウが黄色い']),
  SceneDef('donguri', bands: _day, season: Season.autumn,
      captions: ['どんぐり拾い', '秋の公園']),

  // ===== 季節プール: 冬 =====
  SceneDef('yukidaruma', bands: _day, season: Season.winter,
      captions: ['雪だるま作り！', '雪が積もった']),
  SceneDef('yukikaki', bands: _day, season: Season.winter,
      captions: ['雪かき中…ふう', '雪道は気をつけて']),
  SceneDef('kotatsu', bands: _hours(10, 22), season: Season.winter,
      captions: ['こたつでみかん', 'ぬくぬく…']),
  SceneDef('nabe', bands: _hours(17, 21), season: Season.winter,
      captions: ['鍋であったか', '冬は鍋だね']),
  SceneDef('oosouji', bands: _day, season: Season.winter,
      captions: ['大掃除中！', '一年の汚れを落とそう']),
  SceneDef('nengajo', bands: _day, season: Season.winter,
      captions: ['年賀状を投函！', '元日に届くかな']),
  SceneDef('kakizome', bands: _day, season: Season.winter,
      captions: ['書き初め中', '今年の抱負は…']),
  SceneDef('ski', bands: _day, season: Season.winter,
      captions: ['スキー中！', 'ゲレンデ最高']),
  SceneDef('onsen', bands: _hours(15, 23), season: Season.winter,
      captions: ['温泉でリラックス', '雪見風呂…極楽']),
  SceneDef('mochitsuki', bands: _day, season: Season.winter,
      captions: ['餅つき！ぺったん', 'つきたてはおいしい']),
  SceneDef('kamakura', bands: _day, season: Season.winter,
      captions: ['かまくらの中', '雪のおうち']),
  SceneDef('amazake', bands: _day, season: Season.winter,
      captions: ['甘酒であったか', '冬の屋台']),

  // ===== 店舗プール =====
  SceneDef('shinadashi', bands: _store, captions: ['品出し中', '棚をいっぱいに']),
  SceneDef('kenpin', bands: _store, captions: ['検品チェック中', '品質だいじ']),
  SceneDef('nefuda', bands: _store, captions: ['値札付け中', '売価チェック']),
  SceneDef('shishoku', bands: _store, captions: ['試食販売中！', 'いかがですか〜']),
  SceneDef('yuichi', bands: _hours(15, 20), captions: ['夕市タイムセール！', '値引きシール貼り中']),
  SceneDef('junkai', bands: _store, captions: ['店内巡回中', '異常なし！']),
  SceneDef('cart', bands: _store, captions: ['カート回収中', '駐車場をまわり中']),
  SceneDef('yuudou', bands: _store, captions: ['駐車場で誘導中', '安全第一']),
  SceneDef('ouen', bands: _store, captions: ['レジ応援に入り中', 'お待たせしました']),
  SceneDef('kaiten', bands: {6, 7, 8, 9}, captions: ['開店準備中', 'まもなく開店！']),
  SceneDef('heiten', bands: {19, 20, 21, 22}, captions: ['閉店作業中', '今日もおつかれさま']),
  SceneDef('tanaoroshi', bands: _store, captions: ['棚卸し中', '数えるの大事']),
  SceneDef('pop', bands: _store, captions: ['手書きPOP作成中', '売り場を彩ろう']),
  SceneDef('haitatsu', bands: _store, captions: ['配達中', 'お届けにあがります']),
  SceneDef('chirashi', bands: _store, captions: ['チラシ配り中', 'お得情報どうぞ']),
  SceneDef('hacchu', bands: _store, captions: ['発注中（ハンディ使用）', '欠品チェック']),
  SceneDef('receipt', bands: _store, captions: ['レジ点検中', 'ジャーナル確認']),
  SceneDef('kinko', bands: _hours(18, 22), captions: ['入金・金庫作業中', '一日の締め']),
  SceneDef('tsurisen', bands: {7, 8, 9}, captions: ['釣銭準備中', '開店前の大事な仕事']),
  SceneDef('tanafuda', bands: _store, captions: ['棚札の差し替え中', '売価変更あり']),
  SceneDef('haiki', bands: _store, captions: ['値引きシール貼り中', '廃棄チェック']),
  SceneDef('kenshu', bands: _store, captions: ['検収中', '納品チェック']),
  SceneDef('ondo', bands: _store, captions: ['温度チェック中', '冷蔵ケース正常']),
  SceneDef('sendo', bands: _store, captions: ['鮮度チェック中', '青果の見極め']),
  SceneDef('label', bands: _store, captions: ['ラベル発行中', '値札プリンタ稼働']),
  SceneDef('denshi', bands: _store, captions: ['電子棚札チェック中', '表示ぴったり']),
  SceneDef('kago', bands: _store, captions: ['カゴ・カート清掃中', '清潔なお店に']),
  SceneDef('annai', bands: _store, captions: ['お客様をご案内中', '売り場はこちらです']),
  SceneDef('flier', bands: _store, captions: ['チラシをセッティング中', 'DMも並べよう']),
  SceneDef('uketsuke', bands: _store, captions: ['サービスカウンター受付中', 'ご用件をどうぞ']),
  SceneDef('denwa', bands: _store, captions: ['電話応対中', 'お電話ありがとうございます']),
  SceneDef('packing', bands: _store, captions: ['ラッピング中', '進物の包装は丁寧に']),

  // ===== お客様プール =====
  SceneDef('kaimono', bands: _shop, captions: ['お買い物中（客モード）', 'カゴいっぱい']),
  SceneDef('yasai', bands: _shop, captions: ['青果選び中', 'どれが新鮮かな']),
  SceneDef('sakana', bands: _shop, captions: ['鮮魚コーナーで迷い中', '今夜は魚にしようか']),
  SceneDef('hanaya', bands: _shop, captions: ['園芸コーナーで苗選び', '花を育てよう']),
  SceneDef('dogu', bands: _shop, captions: ['工具コーナーで品定め', 'DIYの相棒探し']),
  SceneDef('pet', bands: _shop, captions: ['ペットコーナーで見入り中', '金魚きれい…']),
  SceneDef('selfregi', bands: _shop, captions: ['セルフレジ（客モード）', 'SS-U1 でお会計']),
  SceneDef('foodcourt', bands: _shop, captions: ['フードコートで休憩', 'ひと休み…']),
  SceneDef('ecobag', bands: _shop, captions: ['エコバッグに詰め中', 'マイバッグ持参']),
  SceneDef('kuruma', bands: _shop, captions: ['車に積み込み中', '買い物完了！']),

  // ===== 日常プール =====
  SceneDef('sentaku', bands: _hours(8, 16), captions: ['洗濯物干し中', 'いい天気！']),
  SceneDef('soujiki', bands: _day, captions: ['掃除機がけ中', '部屋をきれいに']),
  SceneDef('curry', bands: _hours(16, 20), captions: ['カレー作り中', 'いい匂い…']),
  SceneDef('okashi', bands: _day, captions: ['お菓子作り中', 'ケーキできた！']),
  SceneDef('gardening', bands: _day, captions: ['ガーデニング中', '花に水やり']),
  SceneDef('tsuri', bands: _hours(6, 17), captions: ['釣り中…', '大物が釣れるかな']),
  SceneDef('cycling', bands: _day, captions: ['サイクリング中', '風が気持ちいい']),
  SceneDef('jogging', bands: {6, 7, 8, 17, 18}, captions: ['ジョギング中', '朝の公園を走る']),
  SceneDef('yoga', bands: _day, captions: ['ヨガ中…', '心も体もすっきり']),
  SceneDef('karaoke', bands: _hours(13, 22), captions: ['カラオケ熱唱中！', 'マイクが離せない']),
  SceneDef('game', bands: _hours(13, 23), captions: ['ゲームに熱中', 'あと一戦だけ…']),
  SceneDef('eiga', bands: _hours(13, 23), captions: ['映画鑑賞中', 'ポップコーン必須']),
  SceneDef('knitting', bands: _day, captions: ['編み物中', 'セーター編んでる']),
  SceneDef('shogi', bands: _day, captions: ['将棋で考え中…', '次の一手は']),
  SceneDef('piano', bands: _day, captions: ['ピアノ練習中', '素敵な音色']),
  SceneDef('sauna', bands: _hours(17, 23), captions: ['サウナでととのい中', '汗すっきり']),
  SceneDef('neko', bands: _day, captions: ['猫とじゃれ中', '猫じゃらしに夢中']),
];

/// 全シーンパターン。
final List<ScenePattern> kScenePatterns = _buildPatterns();

List<ScenePattern> _buildPatterns() {
  final out = <ScenePattern>[];
  for (final d in kSceneDefs) {
    for (var i = 0; i < d.captions.length; i++) {
      out.add(ScenePattern(
        id: '${d.name}_${i + 1}',
        scene: d.name,
        asset: d.asset,
        caption: d.captions[i],
        bands: d.bands,
        season: d.season,
        special: d.special,
        rare: d.rare,
      ));
    }
  }
  return out;
}

/// 別シーンの総数（GIF の種類数）。
int get kSceneCount => kSceneDefs.length;

/// 時計画面のシーン抽選ロジック（純粋・テスト可能）。
class SceneScheduler {
  SceneScheduler._();

  /// レア出現ロールの当選確率。
  static const double rareChance = 0.04;

  /// その日に有効な special パターン一覧。
  static List<ScenePattern> specialPatternsFor(DateTime date) =>
      kScenePatterns.where((p) => p.special?.matches(date) ?? false).toList();

  static ScenePattern _choose(
      List<ScenePattern> pool, Random rng, Set<String> recentIds) {
    var candidates = pool.where((p) => !recentIds.contains(p.id)).toList();
    if (candidates.isEmpty) candidates = pool;
    return candidates[rng.nextInt(candidates.length)];
  }

  /// 現在時刻に合うパターンを1件選ぶ。
  ///
  /// 1. その日だけ（special）がある日は special プール最優先。
  /// 2. 次に確率 [rareChance] でレアロール。
  /// 3. 通常は季節プール＋時間帯に合うパターンから選ぶ。
  /// いずれも [recentIds] を避ける（空になる場合は無視）。
  static ScenePattern pick(
    DateTime now,
    Random rng, {
    Set<String> recentIds = const {},
  }) {
    final specials = specialPatternsFor(now);
    if (specials.isNotEmpty) {
      return _choose(specials, rng, recentIds);
    }
    if (rng.nextDouble() < rareChance) {
      final rarePool = kScenePatterns.where((p) => p.rare).toList();
      if (rarePool.isNotEmpty) return _choose(rarePool, rng, recentIds);
    }
    final season = seasonOf(now);
    var pool = kScenePatterns
        .where((p) =>
            !p.rare &&
            !p.isSpecial &&
            p.bands.contains(now.hour) &&
            (p.season == null || p.season == season))
        .toList();
    if (pool.isEmpty) {
      pool = kScenePatterns
          .where((p) => !p.rare && !p.isSpecial && p.bands.contains(now.hour))
          .toList();
    }
    if (pool.isEmpty) {
      pool = kScenePatterns.where((p) => !p.rare && !p.isSpecial).toList();
    }
    return _choose(pool, rng, recentIds);
  }
}
