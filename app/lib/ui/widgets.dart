import 'dart:io';

import 'package:flutter/material.dart';

import '../shared/data/models.dart';
import 'theme.dart';

String formatMs(int ms) {
  final d = Duration(milliseconds: ms);
  final m = d.inMinutes.toString().padLeft(2, '0');
  final s = (d.inSeconds % 60).toString().padLeft(2, '0');
  return '$m:$s';
}

String formatDate(DateTime t) {
  String two(int v) => v.toString().padLeft(2, '0');
  return '${t.month}/${t.day} ${two(t.hour)}:${two(t.minute)}';
}

void showSnack(BuildContext context, String msg) {
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(content: Text(msg), behavior: SnackBarBehavior.floating));
}

class SectionTitle extends StatelessWidget {
  const SectionTitle(this.text, {super.key, this.trailing});
  final String text;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.fromLTRB(4, 20, 4, 10),
        child: Row(children: [
          Expanded(
            child: Text(text, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800, letterSpacing: -0.2)),
          ),
          ?trailing,
        ]),
      );
}

class PersonAvatar extends StatelessWidget {
  const PersonAvatar(this.person, {super.key, this.radius = 22});
  final Person person;
  final double radius;

  @override
  Widget build(BuildContext context) {
    final path = person.photoPaths.isEmpty ? null : person.photoPaths.first;
    final exists = path != null && File(path).existsSync();
    return CircleAvatar(
      radius: radius,
      backgroundColor: AppColors.primary.withValues(alpha: 0.12),
      backgroundImage: exists ? FileImage(File(path)) : null,
      child: exists
          ? null
          : Text(person.name.isEmpty ? '?' : person.name.characters.first,
              style: const TextStyle(color: AppColors.primary, fontWeight: FontWeight.w700)),
    );
  }
}

class StatusChip extends StatelessWidget {
  const StatusChip(this.job, {super.key});
  final Job job;

  @override
  Widget build(BuildContext context) {
    late final String label;
    late final Color color;
    switch (job.status) {
      case JobStatus.processing:
        label = '처리 중 ${(job.progress * 100).round()}%';
        color = AppColors.primary;
      case JobStatus.failed:
        label = '실패';
        color = AppColors.warn;
      case JobStatus.done:
        if (job.pendingReviewCount > 0) {
          label = '확인 필요 ${job.pendingReviewCount}';
          color = AppColors.text;
        } else {
          label = '완료';
          color = AppColors.ok;
        }
    }
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(20),
      ),
      child: Text(label,
          style: TextStyle(color: color, fontSize: 12, fontWeight: FontWeight.w600)),
    );
  }
}

/// 서버 연결 전(Mock)임을 알리는 띠.
class InfoBanner extends StatelessWidget {
  const InfoBanner({super.key, required this.text, this.icon = Icons.info_outline, this.color});
  final String text;
  final IconData icon;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final c = color ?? AppColors.primary;
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: c.withValues(alpha: 0.07),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: c.withValues(alpha: 0.14)),
      ),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Icon(icon, size: 18, color: c),
        const SizedBox(width: 8),
        Expanded(child: Text(text, style: TextStyle(fontSize: 13, color: c, height: 1.4))),
      ]),
    );
  }
}
