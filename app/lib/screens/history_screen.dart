import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../services/ws_service.dart';
import '../theme/app_theme.dart';
import '../widgets/alert_card.dart';

class HistoryScreen extends StatelessWidget {
  const HistoryScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final ws = context.watch<WsService>();

    return Scaffold(
      appBar: AppBar(
        title: const Text('履歴'),
        actions: [
          if (ws.history.isNotEmpty)
            TextButton(
              onPressed: () {
                ws.history.clear();
                ws.notifyListeners();
              },
              child: const Text('クリア', style: TextStyle(color: AppTheme.textSecondary)),
            ),
        ],
      ),
      body: ws.history.isEmpty
          ? const Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(Icons.history, size: 48, color: AppTheme.textSecondary),
                  SizedBox(height: 12),
                  Text(
                    'まだ報知がありません',
                    style: TextStyle(color: AppTheme.textSecondary),
                  ),
                ],
              ),
            )
          : ListView.builder(
              padding: const EdgeInsets.symmetric(vertical: 8),
              itemCount: ws.history.length,
              itemBuilder: (context, i) => AlertCard(event: ws.history[i]),
            ),
    );
  }
}
