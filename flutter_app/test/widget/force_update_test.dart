import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:vpn_project/features/system_screens/presentation/system_screens.dart';

import '../helpers.dart';

void main() {
  testWidgets('force update: message, Update button, cannot be dismissed', (
    tester,
  ) async {
    await tester.pumpWidget(testApp(const ForceUpdateScreen()));
    expect(find.text('Update required'), findsOneWidget);
    expect(find.widgetWithText(FilledButton, 'Update'), findsOneWidget);

    final popScope = tester.widget<PopScope>(find.byType(PopScope));
    expect(popScope.canPop, isFalse);

    // System back does not leave the screen.
    final handled = await tester.binding.handlePopRoute();
    await tester.pump();
    expect(handled, isTrue);
    expect(find.text('Update required'), findsOneWidget);
  });
}
