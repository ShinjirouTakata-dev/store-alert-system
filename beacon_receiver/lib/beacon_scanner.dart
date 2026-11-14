import 'dart:async';

import 'package:flutter_beacon/flutter_beacon.dart';

import 'aggregator.dart';

/// flutter_beacon の ranging を [TagSighting] のストリームに変換する薄い層。
class BeaconScanner {
  StreamSubscription<RangingResult>? _sub;

  /// ranging の結果が返るたびに呼ばれるコールバック（ビーコン0件でも呼ばれる）。
  /// ScanWatchdog のハートビートに使う。結果が周期的に返っていることと
  /// 「タグが近くに居ない」ことは区別できる。
  void Function()? onRangingResult;

  bool get isScanning => _sub != null;

  /// [targetUuid] が空なら全UUIDを対象にする（RegionはUUID必須のため
  /// その場合は空文字ではなく呼び出し側でUUID設定を必須とする設計：
  /// POCでは店舗UUIDを必ず設定する）。
  Stream<TagSighting> scan(String targetUuid) {
    final controller = StreamController<TagSighting>();
    controller.onCancel = () async {
      // 購読側がキャンセルしたら ranging 自体も止める（張り直し時の漏れ防止）。
      final sub = _sub;
      _sub = null;
      await sub?.cancel();
    };
    () async {
      try {
        await flutterBeacon.initializeAndCheckScanning;
        final regions = <Region>[
          Region(
            identifier: 'store-zone',
            proximityUUID: targetUuid,
          ),
        ];
        _sub = flutterBeacon.ranging(regions).listen(
          (RangingResult result) {
            onRangingResult?.call();
            for (final beacon in result.beacons) {
              controller.add(TagSighting(
                uuid: beacon.proximityUUID,
                major: beacon.major,
                minor: beacon.minor,
                rssi: beacon.rssi,
                seenAt: DateTime.now(),
              ));
            }
          },
          onError: (Object e) => controller.addError(e),
        );
      } catch (e) {
        controller.addError(e);
      }
    }();
    return controller.stream;
  }

  Future<void> stop() async {
    await _sub?.cancel();
    _sub = null;
  }
}
