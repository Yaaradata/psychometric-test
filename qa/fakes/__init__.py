"""Fakes for endpoints that are in api/openapi.yaml but not merged yet (controller, quiz, builder,
report). Everything fake lives here. When a real route merges, the scenario runner sees it in the
app's route table and stops using the fake for that endpoint. Nothing here tests behaviour."""
