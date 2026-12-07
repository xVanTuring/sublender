import pytest
import xmltodict

from sublender import parser
from sublender.parser import sbsarlite
from tests.fixtures import samples


@pytest.fixture(scope="module")
def wood():
    return sbsarlite.parse_sbsar_raw(xmltodict.parse(samples.SINGLE_GRAPH_XML)).graphs[0]


def test_group_tree(wood):
    tree, group_map = parser.parse_sbsar_group(wood)
    assert [g.identifier for g in tree] == ["Global", "Surface", "Shape", "$UNGROUPED$"]
    surface = group_map["Surface"]
    assert [g.identifier for g in surface.sub_group] == ["Surface/Color"]
    assert group_map["Surface/Color"].nameInShort == "Color"
    assert [i.identifier for i in group_map["$UNGROUPED$"].inputs] == ["no_gui"]
    glossy = next(i for i in surface.inputs if i.identifier == "glossy")
    assert glossy.togglebutton is True
    assert glossy.label == "Glossy"
    seed = next(i for i in group_map["Global"].inputs if i.identifier == "$randomseed")
    assert seed.prop == "$randomseed"


def test_uid_prop():
    assert parser.uid_prop("1234") == "sbp_1234"
    assert parser.uid_prop("12-34") == "sbp_12_34"


@pytest.mark.parametrize(
    "expression, expected",
    [
        ('input["a"] && input["b"]', 'input["a"]  and  input["b"]'),
        ('input["a"] || !input["b"]', 'input["a"]  or   not input["b"]'),
        ('input["a"] != 2', 'input["a"] != 2'),
        ('!(input["a"] != 2)', ' not (input["a"] != 2)'),
    ],
)
def test_visible_if_to_python(expression, expected):
    assert parser.visible_if_to_python(expression) == expected


class FakeDelegate:
    def __init__(self, values):
        self.values = values

    def __getitem__(self, key):
        return self.values.get(key, False)


def test_eval_visible_if():
    delegate = FakeDelegate({"glossy": False, "roughness": 0.5})
    assert parser.eval_visible_if(None, delegate) is True
    assert parser.eval_visible_if('!input["glossy"] || input["roughness"] != 0.5', delegate) is True
    assert parser.eval_visible_if('input["glossy"] && input["roughness"] > 0.1', delegate) is False
    assert parser.eval_visible_if("true", delegate) is True
    # Without delegate nothing conditional is shown
    assert parser.eval_visible_if("true", None) is False


def test_eval_visible_if_broken_expression_stays_visible():
    assert parser.eval_visible_if('input["a"] >', FakeDelegate({})) is True
    # Builtins are not reachable from package expressions
    assert parser.eval_visible_if('__import__("os")', FakeDelegate({})) is True
