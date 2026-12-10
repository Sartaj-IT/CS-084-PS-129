import argparse

import pytest

import main


_subcommand_action = next(
    action
    for action in main.build_parser()._actions
    if isinstance(action, argparse._SubParsersAction)
)
COMMANDS = tuple(sorted(_subcommand_action.choices))


@pytest.mark.parametrize("command", COMMANDS)
def test_every_cli_command_parses_help(command, capsys):
    parser = main.build_parser()
    with pytest.raises(SystemExit) as exit_info:
        parser.parse_args([command, "--help"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out
