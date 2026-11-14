import 'package:flutter/material.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

/// 設定QRコードを読み取る画面。読み取れた文字列を返して閉じる。
class QrScanPage extends StatefulWidget {
  const QrScanPage({super.key});

  @override
  State<QrScanPage> createState() => _QrScanPageState();
}

class _QrScanPageState extends State<QrScanPage> {
  final MobileScannerController _controller = MobileScannerController();
  bool _done = false;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _onDetect(BarcodeCapture capture) {
    if (_done) return;
    for (final barcode in capture.barcodes) {
      final value = barcode.rawValue;
      if (value != null && value.isNotEmpty) {
        _done = true;
        Navigator.of(context).pop(value);
        return;
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('設定QRコードを読み取る')),
      body: Column(
        children: [
          Expanded(
            child: MobileScanner(controller: _controller, onDetect: _onDetect),
          ),
          const Padding(
            padding: EdgeInsets.all(16),
            child: Text(
              '設定シートのQRコード、または設定済みの受信機が表示する'
              '「設定QR」にカメラを向けてください。',
              textAlign: TextAlign.center,
            ),
          ),
        ],
      ),
    );
  }
}
