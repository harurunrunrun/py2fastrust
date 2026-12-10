"""Canonical NamedTuple factories preserve typed tuple and source-class semantics."""
import ast
import shutil
import unittest
from py2fastrust import transpile
from tests import test_native_frame_splits as support

CASES = {'fields_repr': 'from typing import NamedTuple\n'
                'class Point(NamedTuple):\n'
                ' x:int\n'
                ' y:int\n'
                'p=Point(2,3)\n'
                'print(p,p.x,p.y,len(p),bool(p),p[0],p[-1])\n',
 'keyword_defaults': 'from typing import NamedTuple\n'
                     'class Edge(NamedTuple):\n'
                     ' src:int\n'
                     ' dst:int=2\n'
                     ' cap:int=3\n'
                     'print(Edge(1),Edge(cap=9,src=4),Edge(dst=7,src=5))\n',
 'type_uses_original_class': 'from typing import NamedTuple\n'
                             'class Route(NamedTuple):\n'
                             ' cost:int\n'
                             'class Other(NamedTuple):\n'
                             ' cost:int\n'
                             'def mark(value):\n'
                             ' print("evaluated")\n'
                             ' return value\n'
                             'saved=Route\n'
                             'value=saved(3)\n'
                             'Route=Other\n'
                             'print(type(mark(value)) is saved,type(value) is Route)\n'
                             'print(type(type(value)) is type)\n'
                             'print(type(type(value)(4)) is saved)\n',
 'type_result_constructor': 'from typing import NamedTuple\n'
                            'class Route(NamedTuple):\n'
                            ' cost:int\n'
                            'value=Route(3)\n'
                            'print(type(value)(4).cost)\n',
 'nested_edge': 'from typing import NamedTuple\n'
                'class Graph:\n'
                ' class Edge(NamedTuple):\n'
                '  src:int\n'
                '  dst:int\n'
                '  cap:int\n'
                '  flow:int\n'
                'print(Graph.Edge(0,1,4,2),Graph.Edge(0,1,4,2).cap)\n',
 'captured_factory_alias': 'import typing as types\n'
                           'Maker=types.NamedTuple\n'
                           'class Pair(Maker):\n'
                           ' left:int\n'
                           ' right:str\n'
                           'print(Pair(1,"a"))\n',
 'unpack_iteration': 'from typing import NamedTuple\n'
                     'class Triple(NamedTuple):\n'
                     ' x:int\n'
                     ' y:int\n'
                     ' z:int\n'
                     'p=Triple(2,3,5)\n'
                     'a,b,c=p\n'
                     'print(a,b,c,list(p),sum(p),tuple(p))\n'
                     'for value in p:print(value,end="|")\n'
                     'print()\n',
 'mixed_unpack': 'from typing import NamedTuple\n'
                 'class Row(NamedTuple):\n'
                 ' number:int\n'
                 ' word:str\n'
                 'r=Row(3,"cat")\n'
                 'a,b=r\n'
                 'print(a,b,list(r),tuple(r))\n',
 'empty_record': 'from typing import NamedTuple\n'
                 'class Empty(NamedTuple):pass\n'
                 'x=Empty()\n'
                 'print(x,len(x),bool(x),tuple(x),x==(),isinstance(x,tuple))\n',
 'structural_equality': 'from typing import NamedTuple\n'
                        'class Left(NamedTuple):\n'
                        ' x:int\n'
                        ' y:int\n'
                        'class Right(NamedTuple):\n'
                        ' x:int\n'
                        ' y:int\n'
                        'a=Left(1,2)\n'
                        'b=Right(1,2)\n'
                        'print(a==b,a==(1,2),(1,2)==a,a!=b,a<Left(2,1))\n',
 'nominal_isinstance': 'from typing import NamedTuple\n'
                       'class Left(NamedTuple):\n'
                       ' x:int\n'
                       'class Right(NamedTuple):\n'
                       ' x:int\n'
                       'for value in [Left(1),Right(1),(1,)]:\n'
                       ' '
                       'print(isinstance(value,Left),isinstance(value,Right),isinstance(value,tuple))\n',
 'slice_returns_plain_tuple': 'from typing import NamedTuple\n'
                              'class Triple(NamedTuple):\n'
                              ' x:int\n'
                              ' y:int\n'
                              ' z:int\n'
                              'p=Triple(1,2,3)\n'
                              'print(p[1:],p[::-1],isinstance(p[1:],Triple),isinstance(tuple(p),Triple))\n',
 'starred_calls': 'from typing import NamedTuple\n'
                  'class Pair(NamedTuple):\n'
                  ' x:int\n'
                  ' y:int\n'
                  'def add(a,b):return a+b\n'
                  'p=Pair(3,4)\n'
                  'print(*p,sep=":")\n'
                  'print(add(*p))\n',
 'field_metadata': 'from typing import NamedTuple\n'
                   'class Point(NamedTuple):\n'
                   ' x:int\n'
                   ' y:str\n'
                   'p=Point(1,"a")\n'
                   'print(Point._fields,p._fields)\n',
 'field_defaults': 'from typing import NamedTuple\n'
                   'class Job(NamedTuple):\n'
                   ' platform:int=5\n'
                   ' worker:str="a"\n'
                   'class Required(NamedTuple):\n'
                   ' value:int\n'
                   'defaults=Job._field_defaults\n'
                   'print(defaults,defaults is Job._field_defaults,Required._field_defaults)\n'
                   'defaults["platform"]=7\n'
                   'print(Job(),Job._field_defaults)\n',
 'field_defaults_mutable_alias': 'from typing import NamedTuple\n'
                                 'class Record(NamedTuple):\n'
                                 ' items:list=[1]\n'
                                 'items=Record._field_defaults["items"]\n'
                                 'items.append(2)\n'
                                 'print(Record().items,Record().items is items)\n',
 'field_descriptor_reads': 'from typing import NamedTuple\n'
                            'class Shipment(NamedTuple):\n'
                            ' label:str\n'
                            ' priority:int\n'
                            'class Other(NamedTuple):\n'
                            ' label:str\n'
                            ' priority:int\n'
                            'get_priority=Shipment.priority\n'
                            'print(get_priority.__get__(Shipment("a",3)),get_priority.__get__(("b",4),Other))\n'
                            'print(get_priority,get_priority.__doc__,get_priority is Shipment.priority)\n'
                            'print(get_priority is Other.priority,get_priority.__get__(None,Shipment) is get_priority)\n',
 'field_descriptor_errors': 'from typing import NamedTuple\n'
                             'class Shipment(NamedTuple):\n'
                             ' label:str\n'
                             ' priority:int\n'
                             'descriptor=Shipment.priority\n'
                             'def args():\n'
                             ' print("evaluated")\n'
                             ' return 99\n'
                             'try:descriptor.__get__(args())\n'
                             'except TypeError as err:print(err)\n'
                             'try:descriptor.__get__(("only",))\n'
                             'except IndexError as err:print(err)\n'
                             'try:descriptor.__get__(None)\n'
                             'except TypeError as err:print(err)\n'
                             'try:descriptor.__get__(instance=args())\n'
                             'except TypeError as err:print(err)\n'
                             'try:descriptor.__get__()\n'
                             'except TypeError as err:print(err)\n',
 'mutable_field_alias': 'from typing import NamedTuple\n'
                        'class Record(NamedTuple):\n'
                        ' items:list\n'
                        ' number:int\n'
                        'items=[1]\n'
                        'p=Record(items,2)\n'
                        'copy=p\n'
                        'items.append(7)\n'
                        'print(p,copy,p.items is items)\n',
 'shared_mutable_default': 'from typing import NamedTuple\n'
                           'class Record(NamedTuple):\n'
                           ' items:list=[]\n'
                           'a=Record()\n'
                           'b=Record()\n'
                           'a.items.append(3)\n'
                           'print(a,b,a.items is b.items)\n',
 'sort_records': 'from typing import NamedTuple\n'
                 'class Point(NamedTuple):\n'
                 ' x:int\n'
                 ' y:int\n'
                 'values=[Point(2,1),Point(1,5),Point(1,2)]\n'
                 'print(sorted(values),sorted(values,key=lambda p:(-p.x,p.y)))\n',
 'annotations_do_not_coerce': 'from typing import NamedTuple\n'
                              'class Item(NamedTuple):\n'
                              ' value:int\n'
                              'print(Item("text"),Item(3),Item(None))\n',
 'constructor_missing': 'from typing import NamedTuple\n'
                        'class Point(NamedTuple):\n'
                        ' x:int\n'
                        ' y:int\n'
                        'print("before")\n'
                        'Point(1)\n',
 'constructor_extra': 'from typing import NamedTuple\n'
                      'class Point(NamedTuple):\n'
                      ' x:int\n'
                      ' y:int\n'
                      'Point(1,2,3)\n',
 'constructor_keyword_error': 'from typing import NamedTuple\n'
                              'class Point(NamedTuple):\n'
                              ' x:int\n'
                              ' y:int\n'
                              'Point(x=1,z=2)\n',
 'constructor_duplicate': 'from typing import NamedTuple\n'
                          'class Point(NamedTuple):\n'
                          ' x:int\n'
                          ' y:int\n'
                          'Point(1,x=2,y=3)\n',
 'default_evaluation_order': 'from typing import NamedTuple\n'
                             'def mark(label,value):\n'
                             ' print(label)\n'
                             ' return value\n'
                             'class Point(NamedTuple):\n'
                             ' x:int=mark("x",1)\n'
                             ' y:int=mark("y",2)\n'
                             'print(Point(),Point(4))\n',
 'constructor_argument_order': 'from typing import NamedTuple\n'
                               'def mark(label,value):\n'
                               ' print(label)\n'
                               ' return value\n'
                               'class Point(NamedTuple):\n'
                               ' x:int\n'
                               ' y:int\n'
                               'print(Point(y=mark("y",2),x=mark("x",1)))\n',
 'unknown_forward_annotations': 'from typing import NamedTuple\n'
                                'class Item(NamedTuple):\n'
                                ' value:UnknownType\n'
                                'print(Item(3))\n',
 'dictionary_key_repr': 'from typing import NamedTuple\n'
                        'class Point(NamedTuple):\n'
                        ' x:int\n'
                        ' y:int\n'
                        'p=Point(1,2)\n'
                        'd={p:3}\n'
                        'print(d,d[(1,2)],next(iter(d)).x)\n',
 'set_key_equality': 'from typing import NamedTuple\n'
                     'class Point(NamedTuple):\n'
                     ' x:int\n'
                     ' y:int\n'
                     'a=Point(1,2)\n'
                     'b=Point(1,2)\n'
                     's={a,b}\n'
                     'print(len(s),a in s,(1,2) in s)\n',
 'dictionary_record_values': 'from typing import NamedTuple\n'
                             'class Edge(NamedTuple):\n'
                             ' to:int\n'
                             ' cap:int\n'
                             'd={1:Edge(2,7),2:Edge(3,4)}\n'
                             'for key,edge in d.items():print(key,edge.to,edge.cap)\n',
 'function_tuple_result': 'from typing import NamedTuple\n'
                          'class Pair(NamedTuple):\n'
                          ' x:int\n'
                          ' y:int\n'
                          'def make(x):return Pair(x,x+1)\n'
                          'a=make(4)\n'
                          'print(a,a.x,a.y)\n',
 'finite_fields': 'from typing import NamedTuple\n'
                  'class Tracked(NamedTuple):\n'
                  ' amount:int\n'
                  'class Priced(NamedTuple):\n'
                  ' label:int\n'
                  ' amount:str\n'
                  'def read(record):return record.amount\n'
                  'print(read(Tracked(2)),read(Priced(1,"text")))\n'
                  'for flag in (0,1):\n'
                  ' record=Tracked(3) if flag==0 else Priced(9,"choice")\n'
                  ' print(record.amount)\n',
 'finite_mutable_fields': 'from typing import NamedTuple\n'
                           'class First(NamedTuple):\n'
                           ' items:list\n'
                           'class Other(NamedTuple):\n'
                           ' label:int\n'
                           ' items:list\n'
                           'left=[1]\n'
                           'right=[2]\n'
                           'for flag in (False,True):\n'
                           ' selected=First(left) if flag else Other(8,right)\n'
                           ' selected.items.append(3)\n'
                           'print(left,right)\n',
 'finite_nullable_fields': 'from typing import NamedTuple\n'
                            'class First(NamedTuple):\n'
                            ' x:int\n'
                            'class Second(NamedTuple):\n'
                            ' label:int\n'
                            ' x:int\n'
                            'def read(record):\n'
                            ' try:print(record.x)\n'
                            ' except AttributeError as error:print(error)\n'
                            'read(First(1))\n'
                            'read(Second(2,3))\n'
                            'read(None)\n',
 'nested_tuple_field': 'from typing import NamedTuple\n'
                       'class Point(NamedTuple):\n'
                       ' x:int\n'
                       ' y:int\n'
                       'class Item(NamedTuple):\n'
                       ' point:Point\n'
                       ' cost:int\n'
                       'a=Item(Point(2,5),7)\n'
                       'print(a,a.point.x,tuple(a),a==(Point(2,5),7))\n',
 'nested_missing_argument': 'from typing import NamedTuple\n'
                            'class Graph:\n'
                            ' class Edge(NamedTuple):\n'
                            '  to:int\n'
                            '  cap:int\n'
                            'Graph.Edge(1)\n',
 'future_annotations': 'from __future__ import annotations\n'
                       'from typing import NamedTuple\n'
                       'class Item(NamedTuple):\n'
                       ' payload:UnknownType\n'
                       'print(Item(3))\n',
 'identity': 'from typing import NamedTuple\n'
             'class Item(NamedTuple):\n'
             ' value:int\n'
             'x=Item(1)\n'
             'print(x is x)\n',
 'constructor_starred': 'from typing import NamedTuple\n'
                        'class Pair(NamedTuple):\n'
                        ' x:int\n'
                        ' y:int\n'
                        'args=(3,8)\n'
                        'print(Pair(*args))\n'}

BOUNDARIES = {'observable_annotation_call': 'from typing import NamedTuple\n'
                               'def marker():\n'
                               ' print("annotation")\n'
                               ' return int\n'
                               'class Item(NamedTuple):\n'
                               ' value:marker()\n'
                               'print(Item(3))\n',
 'custom_record_protocol': 'from typing import NamedTuple\n'
                           'class Item(NamedTuple):\n'
                           ' value:int\n'
                           ' def __repr__(self):return "custom"\n'
                           'print(Item(3))\n',
 'field_mutation': 'from typing import NamedTuple\n'
                   'class Point(NamedTuple):\n'
                   ' x:int\n'
                   'p=Point(1)\n'
                   'p.x=2\n',
 'field_descriptor_replacement': 'from typing import NamedTuple\n'
                                 'class Point(NamedTuple):\n'
                                 ' x:int\n'
                                 'p=Point(1)\n'
                                 'Point.x=7\n'
                                 'print(p.x)\n',
 'metadata_replacement': 'from typing import NamedTuple\n'
                         'class Point(NamedTuple):\n'
                         ' x:int\n'
                         'Point._fields=("changed",)\n'
                         'print(Point._fields)\n',
 'effectful_annotation_subscript': 'from typing import NamedTuple\n'
                                   'def marker():\n'
                                   ' print("annotation")\n'
                                   ' return int\n'
                                   'class Point(NamedTuple):\n'
                                   ' x:list[marker()]\n'
                                   'print(Point([3]))\n',
 'tuple_key_alias': 'from typing import NamedTuple\n'
                    'class Point(NamedTuple):\n'
                    ' x:int\n'
                    ' y:int\n'
                    'p=Point(1,2)\n'
                    'd={p:3}\n'
                    'print(d[(1,2)],next(iter(d)).x)\n'
                    'd[(1,2)]=7\n'
                    'print(d,len(d),isinstance(next(iter(d)),Point))\n'}

class NamedTupleProtocolTests(unittest.TestCase):
    def test_field_missing_from_an_alternative_has_a_positioned_diagnostic(self):
        source=('from typing import NamedTuple\n'
                'class First(NamedTuple):\n x:int\n'
                'class Second(NamedTuple):\n y:int\n'
                'value=First(1) if int(input()) else Second(2)\n'
                'print(value.x)\n')
        result=transpile(source)
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].line,7)
        self.assertIn("NamedTuple field 'x'",result.diagnostics[0].message)
        self.assertIn('First[int] | Second[int]',str(result.diagnostics[0]))

    def test_nested_record_type_needs_a_per_value_holder(self):
        source=("from typing import NamedTuple\nclass Outer:\n class Route(NamedTuple):\n  cost:int\n"
                "print(type(Outer.Route(3)) is Outer.Route)\n")
        result=transpile(source)
        self.assertFalse(result.success)
        self.assertEqual(result.diagnostics[0].line,5)
        self.assertIn('NamedTuple actual class-definition holder',result.diagnostics[0].message)
        self.assertIn('Route[int]',str(result.diagnostics[0]))
        self.assertNotIn('unresolved NamedTupleType',str(result.diagnostics[0]))

    def test_unsupported_protocols_are_positioned_and_named(self):
        for name,source in BOUNDARIES.items():
            with self.subTest(case=name):
                result=transpile(source)
                self.assertFalse(result.success,result.diagnostics)
                self.assertEqual(result.diagnostics[0].code,'E006')
                self.assertGreater(result.diagnostics[0].line,0)
                self.assertIn('Source:',str(result.diagnostics[0]))

    def test_factory_keeps_original_ast_nodes(self):
        from py2fastrust.frontend import build_program
        from py2fastrust.native_module_linking import generate_linked
        source=CASES['nested_edge']
        program=build_program(source,'main.py')
        original=[(unit,ast.dump(unit.tree,include_attributes=True),tuple(ast.walk(unit.tree)))for unit in program.units]
        self.assertIsNotNone(generate_linked(program,'i64'))
        for unit,dump,nodes in original:
            self.assertEqual(ast.dump(unit.tree,include_attributes=True),dump)
            self.assertEqual(tuple(ast.walk(unit.tree)),nodes)

@unittest.skipUnless(shutil.which('rustc'),'rustc is required')
class NamedTupleExecutionTests(unittest.TestCase):
    exercise=support.SplitExecutionTests.exercise


def execution(source):
    def test(self):self.exercise(source)
    return test

for name,source in CASES.items():
    setattr(NamedTupleExecutionTests,'test_'+name,execution(source))
