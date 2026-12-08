import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../shared/data/models.dart';
import '../../shared/providers.dart';
import '../../shared/routes/app_router.dart';
import '../../ui/theme.dart';
import '../../ui/widgets.dart';

class PeoplePage extends ConsumerWidget {
  const PeoplePage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final people = ref.watch(peopleProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('등록된 사람')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () => context.push(Routes.personNew),
        icon: const Icon(Icons.person_add_alt_1),
        label: const Text('사람 추가'),
      ),
      body: people.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (e, _) => Center(child: Text('불러오지 못했어요: $e')),
        data: (list) => ListView(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 100),
          children: [
            const InfoBanner(
              text: '여기 등록한 사람은 영상에서 가리지 않아요. 사진은 얼굴 특징값(벡터)으로만 저장돼요.',
              icon: Icons.lock_outline,
            ),
            const SizedBox(height: 12),
            if (list.isEmpty)
              const Padding(
                padding: EdgeInsets.only(top: 60),
                child: Center(child: Text('아직 등록한 사람이 없어요')),
              ),
            for (final p in list) ...[
              _PersonCard(person: p),
              const SizedBox(height: 10),
            ],
          ],
        ),
      ),
    );
  }
}

class _PersonCard extends ConsumerWidget {
  const _PersonCard({required this.person});
  final Person person;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                PersonAvatar(person),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        person.name,
                        style: const TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      Text(
                        '얼굴 ${person.photoCount}장 등록 · ${formatDate(person.createdAt)}',
                        style: TextStyle(
                          fontSize: 12,
                          color: Colors.grey.shade600,
                        ),
                      ),
                    ],
                  ),
                ),
                IconButton(
                  icon: const Icon(Icons.delete_outline),
                  onPressed: () async {
                    final ok = await showDialog<bool>(
                      context: context,
                      builder: (c) => AlertDialog(
                        title: Text('${person.name}님을 삭제할까요?'),
                        content: const Text('삭제하면 이후 영상에서 이 사람도 가려져요.'),
                        actions: [
                          TextButton(
                            onPressed: () => Navigator.pop(c, false),
                            child: const Text('취소'),
                          ),
                          TextButton(
                            onPressed: () => Navigator.pop(c, true),
                            child: const Text(
                              '삭제',
                              style: TextStyle(color: AppColors.warn),
                            ),
                          ),
                        ],
                      ),
                    );
                    if (ok == true) {
                      await ref.read(peopleProvider.notifier).remove(person.id);
                    }
                  },
                ),
              ],
            ),
            if (person.photoPaths.isNotEmpty) ...[
              const SizedBox(height: 10),
              SizedBox(
                height: 64,
                child: ListView.separated(
                  scrollDirection: Axis.horizontal,
                  itemCount: person.photoPaths.length,
                  separatorBuilder: (_, _) => const SizedBox(width: 8),
                  itemBuilder: (_, i) {
                    final f = File(person.photoPaths[i]);
                    return ClipRRect(
                      borderRadius: BorderRadius.circular(10),
                      child: f.existsSync()
                          ? Image.file(
                              f,
                              width: 64,
                              height: 64,
                              fit: BoxFit.cover,
                            )
                          : Container(width: 64, color: Colors.grey.shade200),
                    );
                  },
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
