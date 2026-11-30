import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../shared/data/api_privacy_repository.dart';
import '../../shared/providers.dart';
import '../../ui/theme.dart';

/// 서버 주소 바꾸기(와이파이 PC 서버 ↔ 클라우드 서버). 다시 빌드할 필요 없음.
Future<void> showServerSettings(BuildContext context) =>
    showDialog<void>(context: context, builder: (_) => const _ServerDialog());

class _ServerDialog extends ConsumerStatefulWidget {
  const _ServerDialog();

  @override
  ConsumerState<_ServerDialog> createState() => _ServerDialogState();
}

class _ServerDialogState extends ConsumerState<_ServerDialog> {
  late final _ctrl = TextEditingController(text: ref.read(serverUrlProvider));
  bool? _ok;
  bool _checking = false;

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  Future<void> _check() async {
    setState(() {
      _checking = true;
      _ok = null;
    });
    final ok = await ApiPrivacyRepository.ping(_ctrl.text.trim());
    if (mounted) {
      setState(() {
        _checking = false;
        _ok = ok;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('서버 주소'),
      content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
        TextField(
          controller: _ctrl,
          keyboardType: TextInputType.url,
          autocorrect: false,
          decoration: const InputDecoration(hintText: 'http://192.168.0.10:8000/api'),
          onChanged: (_) => setState(() => _ok = null),
        ),
        const SizedBox(height: 10),
        Text('PC 서버는 폰과 같은 와이파이에 연결한 뒤 PC의 IP를 넣어 주세요.',
            style: TextStyle(fontSize: 12, color: Colors.grey.shade600)),
        if (_ok != null) ...[
          const SizedBox(height: 10),
          Row(children: [
            Icon(_ok! ? Icons.check_circle : Icons.error_outline,
                size: 18, color: _ok! ? AppColors.ok : AppColors.warn),
            const SizedBox(width: 6),
            Expanded(
              child: Text(
                _ok! ? '연결됐어요' : '연결할 수 없어요. 같은 와이파이인지, PC 방화벽을 확인해 주세요.',
                style: TextStyle(fontSize: 13, color: _ok! ? AppColors.ok : AppColors.warn),
              ),
            ),
          ]),
        ],
      ]),
      actions: [
        TextButton(
          onPressed: _checking ? null : _check,
          child: _checking
              ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
              : const Text('연결 확인'),
        ),
        FilledButton(
          style: FilledButton.styleFrom(minimumSize: const Size(0, 40)),
          onPressed: () async {
            await ref.read(serverUrlProvider.notifier).set(_ctrl.text);
            if (context.mounted) Navigator.pop(context);
          },
          child: const Text('저장'),
        ),
      ],
    );
  }
}
