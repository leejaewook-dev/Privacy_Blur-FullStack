import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../shared/data/models.dart';
import '../../shared/providers.dart';
import '../../ui/theme.dart';
import '../../ui/widgets.dart';

/// "확인 필요" 항목: AI가 확신하지 못한 얼굴·글자를 사용자가 결정한다.
class ReviewPage extends ConsumerStatefulWidget {
  const ReviewPage({super.key, required this.jobId});
  final String jobId;

  @override
  ConsumerState<ReviewPage> createState() => _ReviewPageState();
}

class _ReviewPageState extends ConsumerState<ReviewPage> {
  final Map<String, ReviewDecision> _decisions = {};
  bool _saving = false;

  Future<void> _submit(Job job) async {
    setState(() => _saving = true);
    try {
      await ref.read(repositoryProvider).submitReview(
            jobId: job.id,
            decisions: {
              for (final i in job.reviewItems) i.id: _decisions[i.id] ?? i.decision,
            },
            manualMasks: job.manualMasks,
          );
      ref.invalidate(jobProvider(job.id));
      await ref.read(jobsProvider.notifier).refresh();
      if (!mounted) return;
      showSnack(context, '선택한 내용을 반영했어요');
      context.pop();
    } catch (e) {
      if (mounted) showSnack(context, '반영하지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final job = ref.watch(jobProvider(widget.jobId));
    return Scaffold(
      appBar: AppBar(title: const Text('확인 필요')),
      body: job.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (e, _) => Center(child: Text('$e')),
        data: (j) => ListView(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
          children: [
            const InfoBanner(
              text: 'AI가 확신하지 못해 일단 가려 둔 항목이에요. 가릴지 그대로 둘지 골라 주세요.',
              icon: Icons.help_outline,
              color: AppColors.text,
            ),
            const SizedBox(height: 12),
            if (j.reviewItems.isEmpty)
              const Padding(
                padding: EdgeInsets.only(top: 40),
                child: Center(child: Text('확인할 항목이 없어요')),
              ),
            for (final item in j.reviewItems) ...[
              _ItemCard(
                item: item,
                decision: _decisions[item.id] ?? item.decision,
                onChanged: (d) => setState(() => _decisions[item.id] = d),
              ),
              const SizedBox(height: 10),
            ],
          ],
        ),
      ),
      bottomNavigationBar: SafeArea(
        minimum: const EdgeInsets.fromLTRB(16, 8, 16, 12),
        child: GradientButton(
          onPressed: _saving || job.value == null || job.value!.reviewItems.isEmpty
              ? null
              : () => _submit(job.value!),
          child: _saving
              ? const SizedBox(
                  width: 22, height: 22,
                  child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
              : const Text('적용하기'),
        ),
      ),
    );
  }
}

class _ItemCard extends StatelessWidget {
  const _ItemCard({required this.item, required this.decision, required this.onChanged});
  final ReviewItem item;
  final ReviewDecision decision;
  final ValueChanged<ReviewDecision> onChanged;

  @override
  Widget build(BuildContext context) {
    final isFace = item.kind == ReviewKind.face;
    final color = isFace ? AppColors.face : AppColors.text;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Container(
              width: 44,
              height: 44,
              decoration: BoxDecoration(
                color: color.withValues(alpha: 0.12),
                borderRadius: BorderRadius.circular(12),
              ),
              child: Icon(isFace ? Icons.face_outlined : Icons.text_fields, color: color),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(item.title,
                    style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700)),
                const SizedBox(height: 2),
                Text(
                  [
                    formatMs(item.timeMs),
                    if (isFace) '얼굴',
                    if (item.textType != null) item.textType!.label,
                    if (item.similarity != null) '유사도 ${item.similarity!.toStringAsFixed(2)}',
                  ].join(' · '),
                  style: TextStyle(fontSize: 12, color: Colors.grey.shade600),
                ),
              ]),
            ),
            if (item.resolved)
              const Icon(Icons.check_circle, color: AppColors.ok, size: 20),
          ]),
          const SizedBox(height: 10),
          Text(item.detail, style: const TextStyle(fontSize: 13, height: 1.4)),
          const SizedBox(height: 12),
          SizedBox(
            width: double.infinity,
            child: SegmentedButton<ReviewDecision>(
              segments: [
                const ButtonSegment(
                    value: ReviewDecision.mask, icon: Icon(Icons.blur_on), label: Text('가리기')),
                ButtonSegment(
                  value: ReviewDecision.keep,
                  icon: const Icon(Icons.visibility_outlined),
                  label: Text(isFace ? '등록자예요' : '그대로 두기'),
                ),
              ],
              selected: {decision},
              showSelectedIcon: false,
              onSelectionChanged: (s) => onChanged(s.first),
            ),
          ),
        ]),
      ),
    );
  }
}
