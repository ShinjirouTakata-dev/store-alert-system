import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import 'screens/history_screen.dart';
import 'screens/live_screen.dart';
import 'screens/settings_screen.dart';
import 'services/foreground_task_service.dart';
import 'services/notification_service.dart';
import 'services/settings_service.dart';
import 'services/ws_service.dart';
import 'theme/app_theme.dart';

void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  SystemChrome.setSystemUIOverlayStyle(
    const SystemUiOverlayStyle(
      statusBarColor: Colors.transparent,
      statusBarIconBrightness: Brightness.light,
    ),
  );

  final settings = SettingsService();
  await settings.load();

  try {
    await NotificationService.instance.init();
  } catch (_) {}

  // フォアグラウンドサービスでプロセスを維持し、バックグラウンドでも
  // WebSocket 接続が切断されにくくする
  ForegroundTaskService.init();

  final ws = WsService(settings);
  // 前回までの履歴を復元してから接続する（再起動しても履歴が残る）
  await ws.loadHistory();
  await ForegroundTaskService.start();
  ws.addListener(() {
    ForegroundTaskService.updateConnectionState(
      ws.state,
      latestTitle: ws.latestAlert?.title,
    );
  });
  ws.connect();

  runApp(
    MultiProvider(
      providers: [
        ChangeNotifierProvider.value(value: settings),
        ChangeNotifierProvider.value(value: ws),
      ],
      child: const StoreAlertApp(),
    ),
  );
}

class StoreAlertApp extends StatelessWidget {
  const StoreAlertApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: '店舗報知',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.dark(),
      home: const _HomeShell(),
    );
  }
}

class _HomeShell extends StatefulWidget {
  const _HomeShell();

  @override
  State<_HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<_HomeShell> {
  int _index = 0;

  static const _pages = [
    LiveScreen(),
    HistoryScreen(),
    SettingsScreen(),
  ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: IndexedStack(
        index: _index,
        children: _pages,
      ),
      bottomNavigationBar: NavigationBar(
        backgroundColor: AppTheme.surface,
        indicatorColor: AppTheme.accent.withOpacity(0.2),
        selectedIndex: _index,
        onDestinationSelected: (i) => setState(() => _index = i),
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.sensors_outlined),
            selectedIcon: Icon(Icons.sensors, color: AppTheme.accent),
            label: 'ライブ',
          ),
          NavigationDestination(
            icon: Icon(Icons.history_outlined),
            selectedIcon: Icon(Icons.history, color: AppTheme.accent),
            label: '履歴',
          ),
          NavigationDestination(
            icon: Icon(Icons.settings_outlined),
            selectedIcon: Icon(Icons.settings, color: AppTheme.accent),
            label: '設定',
          ),
        ],
      ),
    );
  }
}
