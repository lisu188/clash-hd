"""Pure source, snapshot, menu identity and fitted-display regressions."""
from contextlib import ExitStack,redirect_stderr,redirect_stdout
from copy import deepcopy
import ast
import hashlib
import inspect
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from frame_image import Frame
import resolution_playability as tool


class PlayabilityTests(unittest.TestCase):
    def test_display_fit_covers_every_launcher_preset_without_changing_primary(self):
        for case in tool.matrix.inventory():
            width,height=map(int,case['resolution'].split('x'))
            for screen in ((1024,768),(1920,1080),(3840,2160)):
                w,h=tool.fit_size(width,height,*screen)
                self.assertLessEqual(w,screen[0]);self.assertLessEqual(h,screen[1])
                self.assertLessEqual(abs(w*height-h*width),max(width,height))
                if width<=screen[0] and height<=screen[1]:self.assertEqual((w,h),(width,height))
        for args in ((0,480,1920,1080),(800,600,True,768)):
            with self.assertRaises(ValueError):tool.fit_size(*args)

    def test_whole_menu_identity_excludes_only_cursor_corner_not_missing_labels(self):
        native=Frame.solid((640,480),(40,50,60))
        raw=bytearray(native.tobytes())
        for y in range(32):raw[y*640*3:(y*640+32)*3]=b'\0'*96
        with patch.object(tool,'MENU_RGB_SHA256',hashlib.sha256(raw).hexdigest()):
            image=Frame.solid((1920,1080));image.pixels[300:780,640:1280] = native.pixels
            self.assertTrue(tool.menu_identity(image)['matches_original'])
            image.pixels[310,650] = (99,88,77)
            self.assertTrue(tool.menu_identity(image)['matches_original'])
            image.pixels[485,864] = (0,0,0)
            self.assertFalse(tool.menu_identity(image)['matches_original'])

    def test_primary_conversion_handles_padded_rows_and_requires_complete_palette(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'primary-00.json';w,h,pitch=802,602,804
            raw=(bytes([7])*w+b'\xff\xff')*h
            path.write_text(json.dumps(dict(width=w,height=h,pitch=pitch,proxy_private_palette=True)))
            path.with_suffix('.raw').write_bytes(raw)
            pal=path.with_name('primary-00-palette.bin');pal.write_bytes(bytes(v for i in range(256) for v in (i,i,255-i,0)))
            image,tight=tool.indexed_image(path)
            self.assertEqual(image.size,(w,h));self.assertEqual(tuple(image.pixels[h-1,w-1]),(7,7,248))
            self.assertEqual(tight,bytes([7])*(w*h))
            pal.write_bytes(b'incomplete')
            with self.assertRaises(ValueError):tool.indexed_image(path)

    def test_source_has_no_undefined_module_dependencies(self):
        import builtins
        import symtable
        source=Path(tool.__file__).read_text()
        root=symtable.symtable(source,tool.__file__,'exec')
        known=set(vars(builtins)) | {s.get_name() for s in root.get_symbols() if s.is_assigned() or s.is_imported()} | {'__name__','__file__'}
        pending=[root]
        missing=set()
        while pending:
            table=pending.pop();pending.extend(table.get_children())
            missing.update(s.get_name() for s in table.get_symbols() if s.is_global() and s.is_referenced() and s.get_name() not in known)
        self.assertEqual(missing,set())

    def test_state_observer_does_not_add_breakpoints_or_mutate_game_state(self):
        original=tool.matrix.runtime.HARNESS
        generated=tool.observation_source(original)
        self.assertEqual(generated.count('AddBreakpoint('),original.count('AddBreakpoint('))
        self.assertIn('map_state(s,out,sample);',generated)
        for name in ('WriteVirtual(','SetThreadContext(','.call ','SetCurrentThreadId('):
            self.assertNotIn(name,tool.STATE_HELPER)
        with self.assertRaises(ValueError):tool.observation_source(generated)

    def test_input_receipt_rejects_missing_or_partial_aims(self):
        valid=dict(all_steps_accounted=True,steps=[dict(clicked=True,aim={'converged':True})])
        self.assertTrue(tool.input_success(valid))
        for value in ({},dict(all_steps_accounted=True,steps=[]),dict(valid,all_steps_accounted=False),
                      dict(valid,steps=[dict(clicked=True,aim={'converged':False})])):
            self.assertFalse(tool.input_success(value))

    def test_dry_run_and_missing_approval_never_start_runtime(self):
        with patch.object(sys,'argv',['test']),patch.object(tool,'run',side_effect=AssertionError('no runtime')),redirect_stdout(io.StringIO()) as output:
            self.assertEqual(tool.main(),0);self.assertFalse(json.loads(output.getvalue())['executed'])
        with patch.object(sys,'argv',['test','--execute']),patch.object(tool,'run',side_effect=AssertionError('no runtime')),redirect_stderr(io.StringIO()),self.assertRaises(SystemExit) as status:
            tool.main()
        self.assertEqual(status.exception.code,2)

    def test_current_classic_matrix_routes_the_actual_corrected_launcher(self):
        self.assertEqual(tool.matrix.BACKENDS['classic'],'classic')
        manifest=tool.matrix.presets.load_manifest()
        for profile in ('classic','framed','completehd','modalwidgets'):
            config=manifest['profiles'][profile]
            for resolution in ('1920x1080','2560x1440','3840x2160'):
                with self.subTest(profile=profile,resolution=resolution):
                    case=tool.matrix.select_case(profile,resolution)
                    self.assertEqual(case['recipe_revision'],'hd_multires_v1')
                    self.assertEqual(case['stage'],manifest['stable_stage']+f'-{profile}-hd-multires-validation')
                    legacy=config['wide_menu_recipe'] if profile=='classic' else config
                    if profile in ('completehd','modalwidgets') and resolution!='1920x1080':
                        with self.assertRaises(tool.matrix.presets.DisplayPlanError) as rejected:
                            tool.matrix.presets.resolve_plan(renderer=profile,resolution=resolution,
                                stage=legacy['stage'],manifest=manifest)
                        self.assertEqual(rejected.exception.code,'unsupported_resolution')
                        continue
                    frozen=tool.matrix.presets.resolve_plan(renderer=profile,resolution=resolution,
                        stage=legacy['stage'],manifest=manifest)
                    self.assertEqual((frozen.stage,frozen.recipe_revision),
                        (legacy['stage'],legacy['recipe_revision']))

    def test_selected_unit_requires_live_map_context_and_bounded_index(self):
        state=dict(selected_stack=6,render_hook=0x40ad40,map_active_word=1,world_width=50,world_height=50)
        self.assertTrue(tool.selected_unit([state]))
        for key,value in (('selected_stack',True),('selected_stack',0xffffffff),('selected_stack',500),
                          ('render_hook',0x4617a0),('map_active_word',0),('world_width',0),('world_height',101)):
            self.assertFalse(tool.selected_unit([dict(state,**{key:value})]))
        self.assertFalse(tool.selected_unit([]))

    def test_early_exit_or_short_observation_is_not_full_runtime_success(self):
        prefix=('REAL_LOADED pid=123 base=00400000 entry=004731b6 executable_sections_match=1\n'
                'REAL_EXE_ENTRY observed=1\n')
        suffix='\nREAL_CLEANUP absent=1 exit=80004005\n'
        end='REAL_END entered=1 exited=0 exception_stop=0 elapsed_ms=110000'
        self.assertTrue(tool.full_observation(prefix+end+suffix,0)['observation_complete'])
        for value in (end.replace('110000','109999'),end.replace('exited=0','exited=1'),end.replace('exception_stop=0','exception_stop=1')):
            self.assertFalse(tool.full_observation(prefix+value+suffix,0)['observation_complete'])

    def test_override_checks_actual_predecessor_recipe_and_probe_before_output(self):
        from src.patcher import native_present_bounds as correction
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);base=root/'baseline.exe';base.write_bytes(b'synthetic predecessor')
            original=root/'original.exe';original.write_bytes(b'synthetic original')
            image=b'synthetic new candidate';probe='synthetic probe'
            original_metadata=dict(profile='classic',resolution='3840x2160',recipe_revision=correction.REVISION,
                base_candidate_sha256=tool.matrix.digest(base),candidate_sha256=hashlib.sha256(image).hexdigest(),
                probe_sha256=hashlib.sha256(probe.encode()).hexdigest(),stage='synthetic-nativepresent-validation',
                source_hashes={'tools/resolution_playability.py':tool.matrix.digest(Path(tool.__file__))})
            baseline=dict(candidate_sha256=tool.matrix.digest(base),launcher_build={'fixture':True})
            for key,value in (('base_candidate_sha256','a'*64),('candidate_sha256','b'*64),('probe_sha256','c'*64),
                              ('profile','framed'),('resolution','800x600'),('recipe_revision','legacy')):
                metadata=dict(original_metadata,**{key:value})
                with patch.object(correction,'build_candidate',return_value=(image,metadata,probe)),self.assertRaises(ValueError):
                    tool.stage_present_override(original,'classic','3840x2160',root,base,baseline)
                self.assertFalse((root/'native-present').exists())
            with patch.object(correction,'build_candidate',return_value=(image,original_metadata,probe)):
                target,built=tool.stage_present_override(original,'classic','3840x2160',root,base,baseline)
            self.assertEqual(target.read_bytes(),image)
            self.assertEqual(built['recipe_revision'],correction.REVISION)
            self.assertEqual(built['predecessor_launcher_build'],baseline['launcher_build'])
            self.assertEqual(base.read_bytes(),b'synthetic predecessor')

    @staticmethod
    def map_state(**overrides):
        return dict(dict(render_hook=0x40ad40,game_data=0x3800000,map_active_word=0x4100000,
                         map_surface=0x4200000,map_pixels=0x4300000,native_modal_word=0,
                         world_width=50,world_height=50,scroll_x=26,scroll_y=39),**overrides)

    def test_screen_owner_takes_precedence_over_retained_map_buffers(self):
        self.assertTrue(tool.screen_context(self.map_state())['ordinary_map'])
        result=tool.screen_context(self.map_state(render_hook=0x422020))
        self.assertEqual(result['screen'],'castle_overview');self.assertFalse(result['ordinary_map'])
        self.assertFalse(tool.screen_context(self.map_state(render_hook=0x4617a0))['ordinary_map'])

    def test_map_context_rejects_partial_modal_and_malformed_observations(self):
        for key,value in (('render_hook',True),('game_data',0),('map_active_word',False),('map_surface',None),
                          ('map_pixels',0xffffffff+1),('native_modal_word',1),('native_modal_word',False),
                          ('world_width',101),('world_height','50'),('scroll_x',-1),('scroll_y',50),('scroll_y',True)):
            with self.subTest(key=key,value=value):
                self.assertFalse(tool.screen_context(self.map_state(**{key:value}))['ordinary_map'])
        for key in self.map_state():
            state=self.map_state();del state[key]
            self.assertFalse(tool.screen_context(state)['ordinary_map'])

    def test_snapshot_requires_same_index_state_and_paused_primary(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'primary-10.json';state=root/'map-state-10.json'
            path.write_text(json.dumps({'paused':True}))
            (root/'map-state-09.json').write_text(json.dumps(self.map_state()))
            self.assertFalse(tool.primary_context(path)['ordinary_map'])
            state.write_text(json.dumps(self.map_state()))
            result=tool.primary_context(path)
            self.assertTrue(result['ordinary_map']);self.assertEqual(result['state_sample'],state.name)
            self.assertEqual(result['state_sha256'],hashlib.sha256(state.read_bytes()).hexdigest())
            self.assertEqual(result['primary_metadata_sha256'],hashlib.sha256(path.read_bytes()).hexdigest())
            for value in ({},{'paused':1},{'paused':False},[]):
                path.write_text(json.dumps(value));self.assertFalse(tool.primary_context(path)['ordinary_map'])
            path.write_text(json.dumps({'paused':True}))
            for value in ('incomplete','[]','null'):
                state.write_text(value);self.assertFalse(tool.primary_context(path)['ordinary_map'])

    def test_final_castle_samples_are_retained_but_never_audited_as_map(self):
        import frame_surface_audit as frame
        import action_bar_surface_audit as bar
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for index in range(4):
                (root/f'primary-{index:02}.json').write_text(json.dumps({'paused':True}))
                state=self.map_state(render_hook=0x40ad40 if index==0 else 0x422020)
                (root/f'map-state-{index:02}.json').write_text(json.dumps(state))
            with patch.object(frame,'audit_surface',side_effect=AssertionError('not a map')), \
                 patch.object(bar,'compare_cells',side_effect=AssertionError('not a map')), \
                 patch.object(tool,'indexed_image',side_effect=AssertionError('not a map')):
                rows=tool.validate_map_pixels(root,root/'absent-artwork','modalwidgets','1024x768')
            self.assertEqual([r['sample'] for r in rows],['primary-01.json','primary-02.json','primary-03.json'])
            self.assertTrue(all(r['screen_context']['screen']=='castle_overview' for r in rows))
            self.assertTrue(all(not r['map_audit_applicable'] and r['frame'] is None and r['action_cells']==[] for r in rows))
            self.assertFalse(tool.map_controls_passed(rows))

    def test_actual_map_still_runs_both_artwork_audits_and_keeps_pixel_failures(self):
        import frame_surface_audit as frame
        import action_bar_surface_audit as bar
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'gfx3.res').write_bytes(b'fixture');(root/'minimum.res').write_bytes(b'fixture')
            for index in range(3):
                (root/f'primary-{index:02}.json').write_text(json.dumps({'paused':True}))
                (root/f'map-state-{index:02}.json').write_text(json.dumps(self.map_state()))
            cells=[dict(cell=i,exact_source_match=True) for i in range(6)]
            with patch.object(frame,'load_native_frame',return_value=object()), \
                 patch.object(bar,'load_sprites',return_value=({},'fixture')), \
                 patch.object(tool,'indexed_image',return_value=(Frame.solid((1024,768)),b'fixture')), \
                 patch.object(frame,'audit_surface',return_value={'structural_border_exact':True}) as edges, \
                 patch.object(bar,'compare_cells',return_value=cells) as actions:
                rows=tool.validate_map_pixels(root,root,'framed','1024x768')
                self.assertEqual(edges.call_count,3);self.assertEqual(actions.call_count,3)
                self.assertTrue(tool.map_controls_passed(rows))
                edges.return_value={'structural_border_exact':False}
                self.assertFalse(tool.map_controls_passed(tool.validate_map_pixels(root,root,'framed','1024x768')))
                edges.return_value={'structural_border_exact':True};cells[-1]['exact_source_match']=False
                self.assertFalse(tool.map_controls_passed(tool.validate_map_pixels(root,root,'framed','1024x768')))
                cells[-1]['exact_source_match']=True
                edges.reset_mock()
                classic=tool.validate_map_pixels(root,root,'classic','1024x768')
                self.assertTrue(tool.map_controls_passed(classic));edges.assert_not_called()
                self.assertTrue(all(r['frame'] is None and r['frame_source_sha256'] is None for r in classic))

    def test_map_pass_requires_three_applicable_samples_and_all_six_cells(self):
        row=dict(map_audit_applicable=True,screen_context={'ordinary_map':True},frame_required=True,
                 frame={'structural_border_exact':True},action_cells=[{}]*6,action_cells_exact=True)
        self.assertTrue(tool.map_controls_passed([row]*3))
        for changed in (dict(row,map_audit_applicable=False),dict(row,screen_context={'ordinary_map':False}),
                        dict(row,action_cells=[{}]*5),dict(row,action_cells_exact=False),
                        dict(row,frame={'structural_border_exact':False}),dict(row,frame_required=None)):
            self.assertFalse(tool.map_controls_passed([row,row,changed]))
        self.assertFalse(tool.map_controls_passed([row]*2))
        self.assertFalse(tool.map_controls_passed([row]*4))

    def test_success_requires_input_pixels_cleanup_and_original_identity(self):
        flags=['--mode','foreground-diagnostic','--execute','--approval-text','test','--runtime','a','--manifest','b','--proxy','c','--out','d']
        success=dict(errors=[],menu_and_campaign_input_passed=True,map_controls_pixels_passed=True,
                     outcome={'observation_complete':True},reference_unchanged=True,retained_process_exited=True,native_input_passed=True,unit_selected_observed=True)
        for field in (None,'menu_and_campaign_input_passed','map_controls_pixels_passed','outcome','reference_unchanged','retained_process_exited','native_input_passed','unit_selected_observed'):
            row=dict(success)
            if field:row[field]={'observation_complete':False} if field=='outcome' else False
            with patch.object(sys,'argv',['test',*flags]),patch.object(tool,'run',return_value=row),redirect_stdout(io.StringIO()):
                self.assertEqual(tool.main(),0 if field is None else 1)


class HiddenAcceptanceTests(unittest.TestCase):
    @staticmethod
    def passing_report():
        return dict(errors=[],ordinary_controlled_input_passed=True,
            actions=[dict(name='select',passed=True,native_dispatch={'passed':True},
                          state_transition={'selection_state_transition':True}),
                     dict(name='move',passed=True,native_dispatch={'passed':True},
                          state_transition={'movement_state_transition':True})],
            outcome={'observation_complete':True},reference_unchanged=True,candidate_unchanged=True,
            working_original_unchanged=True,retained_process_exited=True,sources_unchanged=True,
            startup_retired_before_actions=True,map_controls_pixels_passed=True,
            host_cleanup=dict(host_exited=True,job_empty=True,handles_closed=True),
            native_input_passed=False,manual_input_proof=False,promotion_ready=False)

    def test_hidden_success_requires_every_identity_cleanup_and_interval_gate(self):
        good=self.passing_report()
        self.assertTrue(tool.hidden_success(good))
        for name in ('ordinary_controlled_input_passed','reference_unchanged','candidate_unchanged',
                     'working_original_unchanged','retained_process_exited','sources_unchanged',
                     'startup_retired_before_actions','map_controls_pixels_passed'):
            for value in (False,None,1):
                bad=deepcopy(good);bad[name]=value
                with self.subTest(field=name,value=value):self.assertFalse(tool.hidden_success(bad))
        for name in ('host_exited','job_empty','handles_closed'):
            bad=deepcopy(good);bad['host_cleanup'][name]=False
            with self.subTest(cleanup=name):self.assertFalse(tool.hidden_success(bad))
        for mutation in (lambda r:r.update(errors=['failed']),
                         lambda r:r.update(outcome={'observation_complete':False}),
                         lambda r:r.pop('host_cleanup')):
            bad=deepcopy(good);mutation(bad);self.assertFalse(tool.hidden_success(bad))

    def test_hidden_acceptance_rejects_duplicate_unproven_or_incomplete_actions(self):
        good=self.passing_report()
        for actions in ([],good['actions'][:1],list(reversed(good['actions'])),
                        [good['actions'][0]]*2,[dict(passed=True)]*2):
            self.assertFalse(tool.hidden_success(dict(good,actions=actions)))
        for index in (0,1):
            for field in ('passed','native_dispatch','state_transition'):
                for missing in (True,False):
                    bad=deepcopy(good)
                    if missing:bad['actions'][index].pop(field)
                    else:bad['actions'][index][field]=False if field=='passed' else {}
                    with self.subTest(action=index,field=field,missing=missing):
                        self.assertFalse(tool.hidden_success(bad))

    def test_default_hidden_cli_uses_controlled_acceptance_without_os_input_claim(self):
        flags=['--execute','--approval-text','test','--runtime','a','--manifest','b','--proxy','c','--out','d']
        for passed in (True,False):
            report=self.passing_report()
            if not passed:report['actions'][1]['state_transition']={}
            with patch.object(sys,'argv',['test',*flags]),patch.object(tool,'run',return_value=report) as run,redirect_stdout(io.StringIO()):
                self.assertEqual(tool.main(),0 if passed else 1)
            self.assertEqual(run.call_args.args[0].mode,'hidden-controlled')
        self.assertFalse(self.passing_report()['manual_input_proof'])

    def test_explicit_mode_routes_only_to_its_matching_driver(self):
        from types import SimpleNamespace
        for mode in ('hidden-controlled','foreground-diagnostic'):
            with patch.object(tool,'run_hidden',return_value='hidden') as hidden,patch.object(tool,'run_foreground',return_value='foreground') as foreground:
                self.assertEqual(tool.run(SimpleNamespace(mode=mode)),'hidden' if mode=='hidden-controlled' else 'foreground')
                self.assertEqual(hidden.call_count,int(mode=='hidden-controlled'))
                self.assertEqual(foreground.call_count,int(mode=='foreground-diagnostic'))

    def test_hidden_map_actions_have_no_fixed_click_or_os_delivery_path(self):
        source=inspect.getsource(tool.measured_actions)
        tree=ast.parse(source)
        clicks=[node for node in ast.walk(tree) if isinstance(node,ast.Call) and
                isinstance(node.func,ast.Attribute) and node.func.attr=='click']
        self.assertEqual(len(clicks),1)
        self.assertIsInstance(clicks[0].args[1],ast.Subscript)
        self.assertEqual(ast.unparse(clicks[0].args[1]),"validation['point']")
        self.assertIn('planner.revalidate_before_click(plan,before,action)',source)
        self.assertIn('planner.verify_selection',source);self.assertIn('planner.verify_movement',source)
        hidden_source=source+inspect.getsource(tool.run_hidden)
        for forbidden in ('run_input(', 'SendInput(', 'SetCursorPos(', 'runner_menu_input', '--aim-points'):
            self.assertNotIn(forbidden,hidden_source)
        composed=tool.native_phase_source(1024,768)
        self.assertIn('if (!phases.enabled && GetTickCount64()>=next)',composed)
        self.assertIn('snapshot(s,out,capture_index,proxy)',composed)
        self.assertLess(composed.index('if (startup.on_event('),composed.index('if (phases.on_event('))


class PreparedCandidateTests(unittest.TestCase):
    def fixture(self,profile):
        from types import SimpleNamespace
        temporary=tempfile.TemporaryDirectory(prefix='clash-prepared-receipt-')
        self.addCleanup(temporary.cleanup)
        root=Path(temporary.name)
        exe=root/'synthetic.exe';exe.write_bytes(b'Non-executable prepared-candidate fixture')
        probe=exe.with_suffix('.cdb');probe.write_text('Synthetic probe, never executed\n',encoding='ascii')
        metadata_path=exe.with_suffix('.candidate.json')
        case=tool.matrix.select_case(profile,'1024x768')
        sources={'tools/test_resolution_playability.py':tool.matrix.digest(Path(__file__))}
        original_field,schema=('base_sha256',1) if profile=='completehd' else (
            'original_sha256','clash95_framed_modal_widgets_candidate_v1')
        metadata=dict(schema=schema,candidate_sha256=tool.matrix.digest(exe),source_hashes=sources,
                      **{original_field:tool.matrix.runtime.ORIGINAL_SHA256},
                      **{key:case[key] for key in ('stage','resolution','recipe_revision')})
        build=dict(base_sha256=tool.matrix.runtime.ORIGINAL_SHA256,output_sha256=tool.matrix.digest(exe),
                   display_plan=dict(renderer=profile,**{key:case[key] for key in ('stage','resolution','recipe_revision')}),
                   candidate_manifest=dict(path=str(metadata_path)),source_sha256=deepcopy(sources),
                   artifact_sha256={exe.name:tool.matrix.digest(exe),probe.name:tool.matrix.digest(probe)})
        receipt=dict(path=str(exe),built=dict(case,candidate_sha256=tool.matrix.digest(exe),launcher_build=build))
        value=SimpleNamespace(exe=exe,probe=probe,metadata_path=metadata_path,metadata=metadata,
                              case=case,build=build,receipt=receipt,path=root/'receipt.json')
        self.write(value,metadata=True)
        return value

    @staticmethod
    def write(value,*,metadata=False):
        if metadata:
            value.metadata_path.write_text(json.dumps(value.metadata),encoding='utf-8')
            digest=tool.matrix.digest(value.metadata_path)
            value.build['candidate_manifest']['sha256']=digest
            value.build['artifact_sha256'][value.metadata_path.name]=digest
        value.path.write_text(json.dumps(value.receipt),encoding='utf-8')

    def test_both_profile_schemas_accept_only_intact_source_bound_artifacts(self):
        for profile in ('completehd','modalwidgets'):
            with self.subTest(profile=profile):
                value=self.fixture(profile)
                before={p.name:p.read_bytes() for p in value.path.parent.iterdir()}
                exe,built=tool.prepared_candidate(value.path,value.case)
                self.assertEqual(exe,value.exe.resolve());self.assertEqual(built,value.receipt['built'])
                self.assertEqual(before,{p.name:p.read_bytes() for p in value.path.parent.iterdir()})

    def test_current_launcher_case_and_display_plan_cannot_be_substituted(self):
        for profile in ('completehd','modalwidgets'):
            for key in ('profile','resolution','stage','recipe_revision','manifest_sha256'):
                value=self.fixture(profile);value.receipt['built'][key]='stale'
                self.write(value)
                with self.subTest(profile=profile,case=key),self.assertRaisesRegex(ValueError,'current launcher case'):
                    tool.prepared_candidate(value.path,value.case)
            for key in ('renderer','resolution','stage','recipe_revision'):
                value=self.fixture(profile);value.build['display_plan'][key]='other'
                self.write(value)
                with self.subTest(profile=profile,display=key),self.assertRaisesRegex(ValueError,'display plan'):
                    tool.prepared_candidate(value.path,value.case)

    def test_original_checksum_and_schema_are_specific_to_the_profile(self):
        for profile in ('completehd','modalwidgets'):
            expected,alternate=('base_sha256','original_sha256') if profile=='completehd' else (
                'original_sha256','base_sha256')
            for defect in ('wrong-schema','missing-field','wrong-original','wrong-build-original'):
                value=self.fixture(profile)
                if defect=='wrong-schema':
                    value.metadata['schema']='clash95_framed_modal_widgets_candidate_v1' if profile=='completehd' else 1
                elif defect=='missing-field':value.metadata[alternate]=value.metadata.pop(expected)
                elif defect=='wrong-original':value.metadata[expected]='a'*64
                else:value.build['base_sha256']='b'*64
                self.write(value,metadata=True)
                with self.subTest(profile=profile,defect=defect),self.assertRaises(ValueError):
                    tool.prepared_candidate(value.path,value.case)

    def test_changed_executable_metadata_and_probe_each_fail_closed(self):
        for field in ('exe','metadata_path','probe'):
            value=self.fixture('modalwidgets');target=getattr(value,field)
            target.write_bytes(target.read_bytes()+b'changed')
            with self.subTest(changed=field),self.assertRaises(ValueError):
                tool.prepared_candidate(value.path,value.case)

    def test_stale_source_and_rebound_metadata_identity_still_fail(self):
        for defect in ('source','candidate','stage','resolution','recipe_revision'):
            value=self.fixture('completehd')
            if defect=='source':
                value.metadata['source_hashes']['tools/test_resolution_playability.py']='c'*64
                value.build['source_sha256']=deepcopy(value.metadata['source_hashes'])
            elif defect=='candidate':value.metadata['candidate_sha256']='d'*64
            else:value.metadata[defect]='stale'
            self.write(value,metadata=True)
            with self.subTest(defect=defect),self.assertRaisesRegex(ValueError,'HD source changed|metadata or source inventory'):
                tool.prepared_candidate(value.path,value.case)

    def test_receipt_manifest_path_and_exact_artifact_inventory_are_bound(self):
        for defect in ('extra-receipt','manifest-path','extra-artifact','missing-artifact'):
            value=self.fixture('modalwidgets')
            if defect=='extra-receipt':value.receipt['unbound']='field'
            elif defect=='manifest-path':value.build['candidate_manifest']['path']=str(value.path.parent/'other.json')
            elif defect=='extra-artifact':value.build['artifact_sha256']['other.exe']='a'*64
            else:value.build['artifact_sha256'].pop(value.probe.name)
            self.write(value)
            with self.subTest(defect=defect),self.assertRaises(ValueError):
                tool.prepared_candidate(value.path,value.case)


class PreparedMatrixTests(unittest.TestCase):
    """Artificial bundles/fake reconstruction only; no game or original assets."""
    def fixture(self,profile='modalwidgets',resolution='1920x1080'):
        from types import SimpleNamespace
        from src.patcher import ordinary_castle_entry_matrix as builder
        temporary=tempfile.TemporaryDirectory(prefix='clash-prepared-matrix-')
        self.addCleanup(temporary.cleanup)
        root=Path(temporary.name).resolve();assets=root/'assets';assets.mkdir()
        original=assets/'clash95.exe';original.write_bytes(b'Artificial original fixture; never executable')
        exe=root/'matrix-fixture.exe';probe=exe.with_suffix('.cdb');manifest=exe.with_suffix('.candidate.json')
        image=b'Artificial matrix fixture; never executable '+profile.encode()+resolution.encode()
        text='.echo ARTIFICIAL_MATRIX_FIXTURE\r\n.echo no_runtime_proof\r\n'
        case=tool.matrix_candidate_case(profile,resolution)
        producer='tools/build_ordinary_castle_entry_matrix_candidate.py'
        metadata=dict(case,original_sha256=tool.matrix.digest(original),candidate_sha256=hashlib.sha256(image).hexdigest(),
            probe_sha256=hashlib.sha256(text.encode()).hexdigest(),
            base_candidate_sha256='a'*64,base_stage='artificial-nativepresent-validation',
            base_candidate=dict(schema='native_map_present_bounds_v1',profile=profile,resolution=resolution,
                                base_candidate=dict(schema='artificial-typed-ancestor',identity='retained')),
            admission=dict(try_enter=0x576000,root_wrapper=0x57679E,wrapper_return=0x5767A9,
                           comparison=0x57606B,hook=0x576075,accept=0x57607B,reject=0x576230,state=0x596000),
            edits=[dict(offset=12,old_hex='00',new_hex='01')],
            probe_contract=dict(initial_breakpoint_required=True,required_chunks=2,relocation_aware=True),
            source_hashes={builder.SOURCE:tool.matrix.digest(tool.matrix.ROOT/builder.SOURCE)},
            validation_stage_only=True,runtime_executed=False,manual_input_proof=False,promotion_ready=False,
            bounded_small_world_integrated=False,predecessor_probe_reusable=False)
        expected=deepcopy(metadata)
        metadata['source_hashes'][producer]=tool.matrix.digest(tool.matrix.ROOT/producer)
        value=SimpleNamespace(root=root,original=original,exe=exe,probe=probe,manifest=manifest,image=image,
            text=text,metadata=metadata,expected=expected,case=case,profile=profile,resolution=resolution,
            original_sha256=metadata['original_sha256'],builder=builder,build_calls=[])
        exe.write_bytes(image);probe.write_bytes(text.encode());self.write(value)
        return value

    @staticmethod
    def write(value):
        value.manifest.write_bytes((json.dumps(value.metadata,indent=2)+'\n').encode())

    @staticmethod
    def verify(value,after_build=None):
        def rebuild(original,profile,resolution):
            value.build_calls.append((original,profile,resolution))
            if after_build:after_build()
            return value.image,deepcopy(value.expected),value.text
        with patch.object(value.builder.pe,'ORIGINAL_SHA256',value.original_sha256), \
                patch.object(value.builder,'build_candidate',side_effect=rebuild):
            return tool.prepared_matrix_candidate(value.exe,original=value.original,
                                                  profile=value.profile,resolution=value.resolution)

    def test_intact_both_profiles_reconstruct_once_without_writes_or_launcher_provenance(self):
        for profile in ('completehd','modalwidgets'):
            value=self.fixture(profile)
            before={p.relative_to(value.root):p.read_bytes() for p in value.root.rglob('*') if p.is_file()}
            exe,built=self.verify(value)
            self.assertEqual(exe,value.exe.resolve())
            self.assertEqual(len(value.build_calls),1)
            self.assertEqual(value.build_calls[0],(value.original.read_bytes(),profile,'1920x1080'))
            self.assertNotIn('launcher_build',built)
            self.assertEqual({k:built[k] for k in value.case},value.case)
            provenance=built['prepared_matrix']
            self.assertEqual(provenance['schema'],tool.PREPARED_MATRIX_SCHEMA)
            self.assertEqual(provenance['source_sha256'],value.metadata['source_hashes'])
            self.assertEqual(provenance['candidate_manifest'],dict(path=str(value.manifest),sha256=tool.matrix.digest(value.manifest)))
            self.assertEqual(provenance['probe'],dict(path=str(value.probe),sha256=tool.matrix.digest(value.probe)))
            self.assertEqual(provenance['artifact_sha256'],{p.name:tool.matrix.digest(p) for p in (value.exe,value.manifest,value.probe)})
            for field in ('probe_executed','runtime_executed','manual_input_proof','promotion_ready'):
                self.assertIs(provenance[field],False)
            self.assertEqual(before,{p.relative_to(value.root):p.read_bytes() for p in value.root.rglob('*') if p.is_file()})
            tool.audit_prepared_matrix(exe,built)

    def test_case_identity_and_source_only_scope_cannot_be_substituted(self):
        mutations=dict(schema='clash95_framed_modal_widgets_candidate_v1',recipe_revision='native_map_present_bounds_v1',
            stage='legacy-modalwidgets-validation',profile='completehd',resolution='1024x768',original_sha256='b'*64,
            validation_stage_only=False,runtime_executed=True,manual_input_proof=True,promotion_ready=True,
            bounded_small_world_integrated=True,predecessor_probe_reusable=True)
        for key,replacement in mutations.items():
            value=self.fixture();value.metadata[key]=replacement;self.write(value)
            with self.subTest(field=key),self.assertRaises(ValueError):self.verify(value)
            self.assertEqual(value.build_calls,[])
        value=self.fixture();value.metadata['schema']='native_map_present_bounds_v1';self.write(value)
        with self.assertRaisesRegex(ValueError,'schema, recipe'):self.verify(value)
        value=self.fixture()
        with self.assertRaisesRegex(ValueError,'Exact prepared launcher receipt'):
            tool.prepared_candidate(value.manifest,tool.matrix.select_case('modalwidgets','1920x1080'))

    def test_source_only_scope_rejects_integer_boolean_substitutes(self):
        for key in ('validation_stage_only','runtime_executed','manual_input_proof','promotion_ready'):
            value=self.fixture();value.metadata[key]=int(value.metadata[key]);self.write(value)
            with self.subTest(field=key),self.assertRaisesRegex(ValueError,'evidence scope'):self.verify(value)

    def test_complete_typed_chain_admission_edits_and_probe_contract_match_reconstruction(self):
        for field in ('base_candidate','base_candidate_sha256','base_stage','admission','edits','probe_contract','candidate_sha256','probe_sha256'):
            value=self.fixture()
            if field=='base_candidate':value.metadata[field]['base_candidate']['identity']='substituted'
            elif field=='admission':value.metadata[field]['state']+=4096
            elif field=='edits':value.metadata[field][0]['old_hex']='ff'
            elif field=='probe_contract':value.metadata[field]['required_chunks']=1
            else:value.metadata[field]='c'*64
            self.write(value)
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'source reconstruction'):self.verify(value)
            self.assertEqual(len(value.build_calls),1)

    def test_missing_stale_and_extra_source_inventory_fail(self):
        for defect in ('missing-matrix','missing-producer','stale-matrix','stale-producer','extra'):
            value=self.fixture();sources=value.metadata['source_hashes']
            producer='tools/build_ordinary_castle_entry_matrix_candidate.py'
            if defect.startswith('missing'):sources.pop(value.builder.SOURCE if defect.endswith('matrix') else producer)
            elif defect.startswith('stale'):sources[value.builder.SOURCE if defect.endswith('matrix') else producer]='d'*64
            else:sources['tools/test_resolution_playability.py']=tool.matrix.digest(Path(__file__))
            self.write(value)
            with self.subTest(defect=defect),self.assertRaises(ValueError):self.verify(value)

    def test_changed_missing_and_lf_only_bundle_members_fail(self):
        for defect in ('exe','manifest','probe','missing-exe','missing-manifest','missing-probe','lf-probe'):
            value=self.fixture();field=defect.removeprefix('missing-')
            path=getattr(value,field if field!='lf-probe' else 'probe')
            if defect.startswith('missing'):path.unlink()
            elif defect=='lf-probe':path.write_bytes(value.text.replace('\r\n','\n').encode())
            elif defect=='manifest':value.metadata['unexpected']='unbound';self.write(value)
            else:path.write_bytes(path.read_bytes()+b'changed')
            with self.subTest(defect=defect),self.assertRaises((ValueError,FileNotFoundError)):self.verify(value)

    def test_duplicate_top_level_and_nested_json_keys_fail_before_reconstruction(self):
        for nested in (False,True):
            value=self.fixture();raw=value.manifest.read_text(encoding='utf-8')
            if nested:raw=raw.replace('"identity": "retained"','"identity": "retained", "identity": "retained"')
            else:raw=raw.replace('{','{"schema": '+json.dumps(value.case['schema'])+',',1)
            value.manifest.write_bytes(raw.encode())
            with self.subTest(nested=nested),self.assertRaisesRegex(ValueError,'Duplicate'):self.verify(value)
            self.assertEqual(value.build_calls,[])

    def test_link_junction_and_original_asset_locations_fail_closed(self):
        value=self.fixture();original_is_symlink=Path.is_symlink
        for linked in (value.exe,value.manifest,value.probe,value.exe.parent,value.original):
            with self.subTest(path=str(linked)),patch.object(Path,'is_symlink',
                    lambda path:True if path==linked else original_is_symlink(path)), \
                    self.assertRaisesRegex(ValueError,'link, junction'):self.verify(value)
        with patch.object(Path,'is_junction',return_value=True,create=True),self.assertRaisesRegex(ValueError,'junction'):
            self.verify(value)
        value.exe=value.original
        with self.assertRaisesRegex(ValueError,'external'):self.verify(value)

    def test_original_identity_is_checked_before_builder(self):
        value=self.fixture();value.original.write_bytes(b'Wrong artificial original')
        with self.assertRaisesRegex(ValueError,'original executable identity'):self.verify(value)
        self.assertEqual(value.build_calls,[])

    def test_source_file_and_parent_links_are_rejected_before_build_and_at_final_audit(self):
        value=self.fixture();exe,built=self.verify(value)
        source=tool.matrix.ROOT/value.builder.SOURCE;original_is_symlink=Path.is_symlink
        for linked in (source,source.parent,tool.matrix.ROOT/'tools/build_ordinary_castle_entry_matrix_candidate.py'):
            with self.subTest(path=str(linked)),patch.object(Path,'is_symlink',
                    lambda path:True if path==linked else original_is_symlink(path)):
                with self.assertRaisesRegex(ValueError,'link, junction'):self.verify(value)
                with self.assertRaisesRegex(ValueError,'link, junction'):tool.audit_prepared_matrix(exe,built)
        with patch.object(Path,'is_junction',lambda path:path==source.parent,create=True), \
                self.assertRaisesRegex(ValueError,'junction'):
            self.verify(value)

    def test_files_changed_during_reconstruction_are_rejected(self):
        for field in ('exe','manifest','probe','original'):
            value=self.fixture();path=getattr(value,field)
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'changed during authentication'):
                self.verify(value,lambda:path.write_bytes(path.read_bytes()+b'late change'))

    def test_sources_are_rechecked_after_reconstruction(self):
        value=self.fixture();verify=tool.matrix.runtime.verify_hd_sources;calls=[]
        def source_check(metadata,root):
            calls.append(deepcopy(metadata['source_hashes']))
            verify(metadata,root)
            if len(calls)==2:raise ValueError('HD source changed after reconstruction')
        with patch.object(tool.matrix.runtime,'verify_hd_sources',side_effect=source_check), \
                self.assertRaisesRegex(ValueError,'after reconstruction'):self.verify(value)
        self.assertEqual(len(calls),2);self.assertEqual(len(value.build_calls),1)

    def test_reconstruction_identity_itself_must_match_expected_case_bytes_and_scope(self):
        for field in ('schema','recipe_revision','stage','profile','resolution','original_sha256',
                      'candidate_sha256','probe_sha256','runtime_executed'):
            value=self.fixture()
            value.expected[field]=True if field=='runtime_executed' else 'incorrect'
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'builder identity'):self.verify(value)

    def test_generic_context_keeps_exact_matrix_identity_and_six_field_contract(self):
        import ordinary_map_input_plan as planner
        value=self.fixture();exe,built=self.verify(value);context=tool.candidate_context(built)
        self.assertEqual(set(context),{'schema','sha256','stage','profile','resolution','layout'})
        self.assertEqual(context,dict(schema=planner.CANDIDATE_SCHEMA,sha256=tool.matrix.digest(exe),
            stage=value.case['stage'],profile=value.profile,resolution=value.resolution,layout=planner.LAYOUT))
        planner.candidate_contract(context)
        for field in ('schema','stage','recipe_revision','resolution'):
            changed=deepcopy(built);changed[field]='legacy'
            with self.subTest(field=field),self.assertRaises(ValueError):tool.candidate_context(changed)
        for field,replacement in (('profile','completehd'),('resolution','1024x768'),('candidate_sha256','f'*64)):
            changed=deepcopy(built);changed[field]=replacement
            with self.subTest(valid_substitute=field),self.assertRaises(ValueError):tool.candidate_context(changed)
        ambiguous=deepcopy(built);ambiguous['launcher_build']={'source_sha256':{}}
        with self.assertRaisesRegex(ValueError,'Ambiguous'):tool.candidate_context(ambiguous)
        for field in ('exe','manifest','probe'):
            path=getattr(value,field);before=path.read_bytes();path.write_bytes(before+b'changed')
            with self.subTest(audit=field),self.assertRaisesRegex(ValueError,'bundle changed'):
                tool.audit_prepared_matrix(exe,built)
            path.write_bytes(before)

    def test_authenticated_context_interoperates_with_sparse_decoder_and_exact_transitions(self):
        import ordinary_map_input_plan as planner
        from test_ordinary_map_observation import fixture,observe,select,put_stack
        value=self.fixture();_,built=self.verify(value);context=tool.candidate_context(built)
        memory,_,identity,lease=fixture()
        identity['candidate_sha256']=context['sha256'];lease['candidate_sha256']=context['sha256']
        memory.pack(0x3000000,'HH',1920,1080)
        memory.pack(0x51D4C0,'HH',1920,1080)
        memory.pack(0x523344,'4H',1674,16,214,214)
        case=(memory,context,identity,lease)
        initial=observe(case)[0];plan=planner.plan_input(initial['snapshot'],context)
        self.assertEqual(initial['receipt']['candidate'],context)
        self.assertEqual(plan['candidate'],context)
        self.assertFalse(plan['runtime_executed']);self.assertFalse(plan['reachability_proven'])
        before_select=observe(case,sequence=2)[0]['snapshot']
        self.assertEqual(planner.revalidate_before_click(plan,before_select,'select')['point'],plan['selection']['point'])
        select(memory)
        after_select=observe(case,sequence=3)[0]['snapshot']
        self.assertTrue(planner.verify_selection(plan,before_select,after_select)['selection_state_transition'])
        before_move=observe(case,sequence=4)[0]['snapshot']
        planner.revalidate_before_click(plan,before_move,'move')
        put_stack(memory,0x2000000,13,11,11,aps=(19,15))
        memory.pack(0x2000000+556374+200*10+2*11,'H',65535)
        after_move=observe(case,sequence=5)[0]['snapshot']
        result=planner.verify_movement(plan,before_move,after_move)
        self.assertTrue(result['movement_state_transition']);self.assertEqual(result['charged_ap'],7)
        wrong_charge=deepcopy(after_move);wrong_charge['stacks'][0]['slots'][0]['ap']+=1
        with self.assertRaises(planner.PlanError):planner.verify_movement(plan,before_move,wrong_charge)
        wrong_owner=deepcopy(initial['snapshot']);wrong_owner['context']['render_hook']=0x4617A0
        with self.assertRaises(planner.PlanError):planner.plan_input(wrong_owner,context)
        identity['candidate_sha256']='f'*64
        with self.assertRaises(planner.PlanError):observe(case,sequence=6)

    def test_cli_opt_in_and_conflicts_preserve_defaults_and_never_execute(self):
        argv=['test','--prepared-matrix-candidate','artificial.exe','--resolution','1920x1080']
        with patch.object(sys,'argv',argv),patch.object(tool,'run',side_effect=AssertionError('no runtime')),redirect_stdout(io.StringIO()) as output:
            self.assertEqual(tool.main(),0)
        result=json.loads(output.getvalue());self.assertFalse(result['executed'])
        self.assertEqual(result['case'],tool.matrix_candidate_case('modalwidgets','1920x1080'))
        for extra in (['--prepared-build','receipt.json'],['--native-present-bounds'],
                      ['--mode','foreground-diagnostic'],['--profile','classic'],['--resolution','3840x2160'],['--execute']):
            with self.subTest(extra=extra),patch.object(sys,'argv',argv+extra), \
                    patch.object(tool,'run',side_effect=AssertionError('no runtime')),redirect_stderr(io.StringIO()),self.assertRaises(SystemExit) as error:
                tool.main()
            self.assertEqual(error.exception.code,2)
        with patch.object(sys,'argv',['test']),redirect_stdout(io.StringIO()) as output:
            self.assertEqual(tool.main(),0)
        self.assertEqual(json.loads(output.getvalue())['case'],tool.matrix.select_case('modalwidgets','1024x768'))

    def test_hidden_driver_uses_same_opt_in_selector_and_preserves_native_acceptance(self):
        from types import SimpleNamespace
        args=SimpleNamespace(profile='modalwidgets',resolution='1920x1080',mode='hidden-controlled',
            prepared_matrix_candidate=Path('artificial.exe'),prepared_build=None,native_present_bounds=False)
        self.assertEqual(tool.candidate_case(args),tool.matrix_candidate_case(args.profile,args.resolution))
        for field,value in (('profile','framed'),('resolution','3840x2160'),('mode','foreground-diagnostic'),
                            ('prepared_build',Path('receipt.json')),('native_present_bounds',True)):
            with self.subTest(field=field),self.assertRaises(ValueError):
                tool.candidate_case(SimpleNamespace(**dict(vars(args),**{field:value})))
        source=inspect.getsource(tool.run_hidden)
        self.assertIn('case=candidate_case(args)',source)
        self.assertIn('prepared_matrix_candidate(args.prepared_matrix_candidate',source)
        self.assertIn('candidate=candidate_context(built)',source)
        self.assertIn('audit_prepared_matrix(exe,built)',source)
        self.assertIn("report['passed']=hidden_success(report)",source)


class PreparedSmallWorldTests(unittest.TestCase):
    """Tiny artificial bundles with mocked reconstruction; no PE or runtime proof."""
    PROFILES=('completehd','modalwidgets')
    RESOLUTIONS=('800x600','1024x768','1280x720','1280x960','1920x1080','802x602')
    SCOPES=dict(validation_stage_only=True,installation_ready=False,runtime_executed=False,
        manual_input_proof=False,promotion_ready=False,bounded_small_world_integrated=True,
        small_world_input_enabled=True,camera_clamp=True,predecessor_probe_reusable=False)

    def fixture(self,profile='modalwidgets',resolution='1920x1080'):
        from types import SimpleNamespace
        from src.patcher import complete_small_world_candidate as builder
        from src.patcher import ordinary_castle_entry_matrix as parent_builder
        temporary=tempfile.TemporaryDirectory(prefix='clash-prepared-small-world-')
        self.addCleanup(temporary.cleanup)
        root=Path(temporary.name).resolve();assets=root/'assets';assets.mkdir()
        original=assets/'clash95.exe';original.write_bytes(b'Artificial original; never executable')
        exe=root/'small-world-fixture.exe';probe=exe.with_suffix('.cdb');manifest=exe.with_suffix('.candidate.json')
        image=b'Artificial complete small-world fixture; never executable '+profile.encode()+resolution.encode()
        text='.echo ARTIFICIAL_SMALL_WORLD_FIXTURE\r\n.echo no_runtime_proof\r\n'
        case=tool.small_world_candidate_case(profile,resolution)
        ancestor=dict(schema='clash95_pe_extension_v1',stage='artificial-framed-validation',
            code_va=0x576000,code_bytes=2048,entry_vas=dict(input_pixel_guard=0x576010),
            minimap_viewport=True,framed_validation=True)
        modal=dict(schema='clash95_framed_modal_candidate_v1',resolution=resolution,base_candidate=ancestor,
                   authenticated_legacy_continuations=[])
        army=dict(schema='clash95_framed_army_candidate_v1',resolution=resolution,base_candidate=modal,
            army_revision='framed_own_army_native_size_v1',code_va=0x577000,code_bytes=4096,
            army_entry_vas=dict(input_clear=0x577010,input_deny=0x577030),
            composition_contract=dict(profile='framed_own_army_composition_v1',hooks=7))
        complete=dict(schema=1,resolution=resolution,predecessor=army)
        node=complete
        if profile=='modalwidgets':
            for kind in ('slots','primary','primary_text','widgets'):
                node=dict(schema=f'clash95_framed_modal_{kind}_candidate_v1',resolution=resolution,base_candidate=node)
        native=dict(schema='native_map_present_bounds_v1',stage='artificial-nativepresent-validation',
            profile=profile,resolution=resolution,base_candidate=node,candidate_sha256='a'*64)
        admission=dict(try_enter=0x576000,root_wrapper=0x57679E,wrapper_return=0x5767A9,
            comparison=0x57606B,hook=0x576075,accept=0x57607B,reject=0x576230,state=0x596000)
        parent=dict(tool.matrix_candidate_case(profile,resolution),candidate_sha256='b'*64,
            original_sha256=tool.matrix.digest(original),base_candidate_sha256='a'*64,
            base_stage=native['stage'],base_candidate=native,admission=admission,
            code_va=0x600000,code_bytes=96,code_sha256='c'*64,
            edits=[dict(offset=12,old_hex='00',new_hex='01')])
        names=('render.full_redraw','render.initial_paint','input.ordinary.x','input.ordinary.y',
               'input.army.x','input.army.y')
        spans={name:dict(offset=20+index,va=0x401014+index,old_hex='90',new_hex='cc',
                        rationale='Artificial exact-span authentication fixture') for index,name in enumerate(names)}
        metadata=dict(case,original_sha256=tool.matrix.digest(original),
            candidate_sha256=hashlib.sha256(image).hexdigest(),probe_sha256=hashlib.sha256(text.encode()).hexdigest(),
            base_candidate_sha256=parent['candidate_sha256'],base_stage=parent['stage'],base_candidate=parent,
            spans=spans,helpers=dict(base_va=0x601000,byte_count=481,sha256='d'*64,
                entry_vas=dict(bounded_render=0x601000),parent_entry_vas=dict(input_pixel_guard=0x576010),
                relocations=[0x201001,0x201010,0x201020,0x201030,0x201040]),
            relocation_contract=dict(old_rvas=[0x1010],added_rvas=[0x201001,0x201010,0x201020,0x201030,0x201040],
                merged_rvas=[0x1010,0x201001,0x201010,0x201020,0x201030,0x201040],
                old_directory_rva=0x202000,old_directory_size=12,old_directory_sha256='e'*64,
                new_directory_rva=0x203000,new_directory_size=32,new_directory_sha256='f'*64),
            inherited_castle_gate=dict(va=0x600000,bytes=96,sha256='c'*64),
            edits=[dict(offset=20,old_hex='90',new_hex='cc')],legacy_verifier_spans=[],
            probe_contract=dict(initial_breakpoint_required=True,required_chunks=2,relocation_aware=True,
                                acceptance_marker='ARTIFICIAL_NOT_RUNTIME_PROOF'),
            source_hashes={name:tool.matrix.digest(tool.matrix.ROOT/name)
                           for name in (builder.SOURCE,parent_builder.SOURCE)},**self.SCOPES)
        expected=deepcopy(metadata)
        metadata['source_hashes'][tool.SMALL_WORLD_PRODUCER]=tool.matrix.digest(tool.matrix.ROOT/tool.SMALL_WORLD_PRODUCER)
        value=SimpleNamespace(root=root,original=original,exe=exe,probe=probe,manifest=manifest,image=image,
            text=text,metadata=metadata,expected=expected,case=case,profile=profile,resolution=resolution,
            original_sha256=metadata['original_sha256'],builder=builder,build_calls=[])
        exe.write_bytes(image);probe.write_bytes(text.encode('ascii'));self.write(value)
        return value

    @staticmethod
    def write(value):
        value.manifest.write_bytes((json.dumps(value.metadata,indent=2)+'\n').encode('utf-8'))

    @staticmethod
    def verify(value,after_build=None):
        def rebuild(original,profile,resolution):
            value.build_calls.append((original,profile,resolution))
            if after_build:after_build()
            return value.image,deepcopy(value.expected),value.text
        with patch.object(value.builder.pe,'ORIGINAL_SHA256',value.original_sha256), \
                patch.object(value.builder,'build_candidate',side_effect=rebuild):
            return tool.prepared_small_world_candidate(value.exe,original=value.original,
                profile=value.profile,resolution=value.resolution)

    @staticmethod
    def replace_same_bytes(path):
        replacement=path.with_name(path.name+'.replacement')
        replacement.write_bytes(path.read_bytes());replacement.replace(path)

    @staticmethod
    def stat_override(info,**changes):
        from types import SimpleNamespace
        fields={name:getattr(info,name) for name in dir(info) if name.startswith('st_')}
        return SimpleNamespace(**dict(fields,**changes))

    def test_all_profiles_and_dimensions_reconstruct_once_without_writes_or_runtime_claims(self):
        for profile in self.PROFILES:
            for resolution in self.RESOLUTIONS:
                with self.subTest(profile=profile,resolution=resolution):
                    value=self.fixture(profile,resolution)
                    before={p.relative_to(value.root):p.read_bytes() for p in value.root.rglob('*') if p.is_file()}
                    exe,built=self.verify(value);provenance=built['prepared_small_world']
                    self.assertEqual(exe,value.exe)
                    self.assertEqual(value.build_calls,[(value.original.read_bytes(),profile,resolution)])
                    self.assertEqual({key:built[key] for key in value.case},value.case)
                    self.assertEqual(provenance['schema'],'clash95_prepared_complete_small_world_v1')
                    self.assertEqual(provenance['source_sha256'],value.metadata['source_hashes'])
                    self.assertEqual(set(provenance['source_identity']),set(value.metadata['source_hashes']))
                    self.assertEqual(provenance['artifact_sha256'],{p.name:tool.matrix.digest(p)
                        for p in (value.exe,value.manifest,value.probe)})
                    self.assertEqual(set(provenance['artifact_identity']),set(provenance['artifact_sha256']))
                    self.assertEqual(provenance['original']['path'],str(value.original))
                    self.assertEqual(provenance['original']['sha256'],value.original_sha256)
                    self.assertEqual(provenance['candidate_manifest']['path'],str(value.manifest))
                    self.assertEqual(provenance['probe']['path'],str(value.probe))
                    for field in ('probe_executed','runtime_executed','manual_input_proof','promotion_ready'):
                        self.assertIs(provenance[field],False)
                    self.assertNotIn('launcher_build',built);self.assertNotIn('prepared_matrix',built)
                    tool.audit_prepared_small_world(exe,built)
                    self.assertEqual(before,{p.relative_to(value.root):p.read_bytes()
                        for p in value.root.rglob('*') if p.is_file()})

    def test_distinct_identity_and_nine_exact_boolean_scopes_fail_before_reconstruction(self):
        mutations=dict(schema='clash95_ordinary_castle_entry_matrix_v1',recipe_revision='ordinary_castle_entry_matrix_v1',
            stage='artificial-predecessor-validation',profile='completehd',resolution='1024x768',original_sha256='0'*64)
        mutations.update({key:not value for key,value in self.SCOPES.items()})
        for key,replacement in mutations.items():
            value=self.fixture();value.metadata[key]=replacement;self.write(value)
            with self.subTest(field=key),self.assertRaises(ValueError):self.verify(value)
            self.assertEqual(value.build_calls,[])
        for key in self.SCOPES:
            for substitute in (int(self.SCOPES[key]),None):
                value=self.fixture();value.metadata[key]=substitute;self.write(value)
                with self.subTest(field=key,substitute=substitute),self.assertRaisesRegex(ValueError,'evidence scope'):
                    self.verify(value)
                self.assertEqual(value.build_calls,[])

    def test_full_typed_parent_helper_gate_relocations_and_all_six_spans_are_compared(self):
        def mutate(metadata,field):
            complete=metadata['base_candidate']['base_candidate']['base_candidate']
            if metadata['profile']=='modalwidgets':
                for _ in range(4):complete=complete['base_candidate']
            if field=='parent-admission':metadata['base_candidate']['admission']['state']+=4096
            elif field=='parent-gate':metadata['base_candidate']['code_sha256']='0'*64
            elif field=='native-ancestor':metadata['base_candidate']['base_candidate']['stage']='substituted'
            elif field=='complete-ancestor':complete['schema']=True
            elif field=='army-owner':complete['predecessor']['composition_contract']['hooks']=6
            elif field=='framed-ancestor':complete['predecessor']['base_candidate']['base_candidate']['minimap_viewport']=False
            elif field=='helper-entry':metadata['helpers']['entry_vas']['bounded_render']+=1
            elif field=='helper-reloc':metadata['helpers']['relocations'][0]+=1
            elif field=='helper-hash':metadata['helpers']['sha256']='0'*64
            elif field=='castle-gate':metadata['inherited_castle_gate']['bytes']=95
            elif field=='merged-highlow':metadata['relocation_contract']['merged_rvas'].pop()
            elif field=='new-directory':metadata['relocation_contract']['new_directory_sha256']='0'*64
            elif field=='probe-contract':metadata['probe_contract']['required_chunks']=1
            elif field=='undeclared-edit':metadata['edits'].append(dict(offset=99,old_hex='00',new_hex='01'))
            elif field=='extra-metadata':metadata['unbound']='unexpected'
            else:metadata['spans'][field]['old_hex']='00'
            if field.startswith(('parent-','native-','complete-','army-','framed-')):
                # Self-reported parent links cannot replace exact reconstruction.
                claimed=hashlib.sha256(json.dumps(metadata['base_candidate'],sort_keys=True).encode()).hexdigest()
                metadata['base_candidate_sha256']=claimed
                metadata['base_candidate']['candidate_sha256']=claimed
        fields=('parent-admission','parent-gate','native-ancestor','complete-ancestor','army-owner',
            'framed-ancestor','helper-entry','helper-reloc','helper-hash','castle-gate','merged-highlow',
            'new-directory','probe-contract','undeclared-edit','extra-metadata',*self.fixture().metadata['spans'])
        for field in fields:
            value=self.fixture();mutate(value.metadata,field);self.write(value)
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'source reconstruction'):self.verify(value)
            self.assertEqual(len(value.build_calls),1)

    def test_changed_bytes_and_probe_with_fresh_claimed_hashes_cannot_authenticate(self):
        for field in ('exe','probe','lf-probe'):
            value=self.fixture();path=value.exe if field=='exe' else value.probe
            raw=path.read_bytes()+b' altered' if field!='lf-probe' else value.text.replace('\r\n','\n').encode()
            path.write_bytes(raw)
            value.metadata['candidate_sha256' if field=='exe' else 'probe_sha256']=hashlib.sha256(raw).hexdigest()
            self.write(value)
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'source reconstruction'):self.verify(value)
            self.assertEqual(len(value.build_calls),1)

    def test_three_members_original_missing_empty_and_oversized_are_rejected_before_build(self):
        original_stat=Path.stat
        for field in ('exe','manifest','probe','original'):
            for defect in ('missing','empty','oversized'):
                value=self.fixture();path=getattr(value,field)
                if defect=='missing':path.unlink()
                elif defect=='empty':path.write_bytes(b'')
                def changed_stat(candidate,*args,**kwargs):
                    info=original_stat(candidate,*args,**kwargs)
                    return self.stat_override(info,st_size=tool.MATRIX_BUNDLE_MAX_BYTES+1) if candidate==path else info
                with self.subTest(field=field,defect=defect),ExitStack() as stack:
                    if defect=='oversized':stack.enter_context(patch.object(Path,'stat',changed_stat))
                    with self.assertRaises((ValueError,FileNotFoundError)):self.verify(value)
                self.assertEqual(value.build_calls,[])

    def test_duplicate_nested_top_level_and_noncanonical_json_are_rejected(self):
        for defect in ('top-duplicate','nested-duplicate','compact','invalid','not-object'):
            value=self.fixture();raw=value.manifest.read_text(encoding='utf-8')
            if defect=='top-duplicate':raw=raw.replace('{','{"schema": '+json.dumps(value.case['schema'])+',',1)
            elif defect=='nested-duplicate':raw=raw.replace('"hooks": 7','"hooks": 7, "hooks": 7')
            elif defect=='compact':raw=json.dumps(value.metadata,separators=(',',':'))
            elif defect=='invalid':raw='{"unterminated"'
            else:raw='[]'
            value.manifest.write_bytes(raw.encode())
            with self.subTest(defect=defect),self.assertRaises(ValueError):self.verify(value)
            self.assertEqual(len(value.build_calls),1 if defect=='compact' else 0)

    def test_source_inventory_missing_stale_and_unexpected_sources_are_rejected(self):
        for defect in ('missing-builder','missing-producer','stale-builder','stale-producer','extra-source'):
            value=self.fixture();sources=value.metadata['source_hashes']
            target=value.builder.SOURCE if defect.endswith('builder') else tool.SMALL_WORLD_PRODUCER
            if defect.startswith('missing'):sources.pop(target)
            elif defect.startswith('stale'):sources[target]='0'*64
            else:sources['tools/test_resolution_playability.py']=tool.matrix.digest(Path(__file__))
            self.write(value)
            with self.subTest(defect=defect),self.assertRaises(ValueError):self.verify(value)
            self.assertEqual(len(value.build_calls),1 if defect=='extra-source' else 0)

    def test_original_hash_and_repository_or_asset_paths_fail_before_build(self):
        value=self.fixture();value.original.write_bytes(b'Wrong artificial original')
        with self.assertRaisesRegex(ValueError,'original executable identity'):self.verify(value)
        self.assertEqual(value.build_calls,[])
        for forbidden in (value.original,tool.matrix.ROOT/'never-created-fixture.exe',value.exe.with_suffix('.dll')):
            with self.subTest(path=forbidden),self.assertRaisesRegex(ValueError,'external'):
                tool.prepared_small_world_candidate(forbidden,original=value.original,
                    profile=value.profile,resolution=value.resolution)

    def test_artifact_original_and_source_links_junctions_and_reparse_points_fail_closed(self):
        value=self.fixture();exe,built=self.verify(value)
        source=tool.matrix.ROOT/value.builder.SOURCE;producer=tool.matrix.ROOT/tool.SMALL_WORLD_PRODUCER
        original_symlink=Path.is_symlink;original_stat=Path.stat
        paths=(value.exe,value.manifest,value.probe,value.original,value.root,source,source.parent,producer)
        for linked in paths:
            for kind in ('symlink','junction','reparse'):
                def linked_stat(candidate,*args,**kwargs):
                    info=original_stat(candidate,*args,**kwargs)
                    return self.stat_override(info,st_file_attributes=0x400) if candidate==linked else info
                with self.subTest(path=linked,kind=kind),ExitStack() as stack:
                    if kind=='symlink':stack.enter_context(patch.object(Path,'is_symlink',
                        lambda path:True if path==linked else original_symlink(path)))
                    elif kind=='junction':stack.enter_context(patch.object(Path,'is_junction',lambda path:path==linked,create=True))
                    else:stack.enter_context(patch.object(Path,'stat',linked_stat))
                    with self.assertRaisesRegex(ValueError,'link, junction'):self.verify(value)
                    with self.assertRaisesRegex(ValueError,'link, junction'):tool.audit_prepared_small_world(exe,built)

    def test_changed_bytes_or_same_bytes_replacement_during_reconstruction_fail(self):
        for field in ('exe','manifest','probe','original'):
            for same_bytes in (False,True):
                value=self.fixture();path=getattr(value,field)
                def change():
                    if same_bytes:self.replace_same_bytes(path)
                    else:path.write_bytes(path.read_bytes()+b'late change')
                with self.subTest(field=field,same_bytes=same_bytes),self.assertRaisesRegex(ValueError,'changed during authentication'):
                    self.verify(value,change)
                self.assertEqual(len(value.build_calls),1)

    def test_snapshot_rejects_replacement_between_identity_and_read(self):
        value=self.fixture();read_bytes=Path.read_bytes;calls=[]
        def replaced_read(path):
            data=read_bytes(path)
            if path==value.exe and not calls:
                calls.append(path)
                replacement=path.with_name(path.name+'.replacement')
                replacement.write_bytes(data);replacement.replace(path)
            return data
        with patch.object(Path,'read_bytes',replaced_read),self.assertRaisesRegex(ValueError,'changed while reading'):
            self.verify(value)
        self.assertEqual(calls,[value.exe]);self.assertEqual(value.build_calls,[])

    def test_source_bytes_and_identities_are_rechecked_after_reconstruction(self):
        for defect in ('source-check','source-identity'):
            value=self.fixture();verify_sources=tool.matrix.runtime.verify_hd_sources
            snapshot=tool._prepared_file_snapshot;calls=[]
            source=tool.matrix.ROOT/value.builder.SOURCE
            def source_check(metadata,root):
                calls.append(deepcopy(metadata['source_hashes']));verify_sources(metadata,root)
                if defect=='source-check' and len(calls)==2:raise ValueError('Source changed after reconstruction')
            def changed_snapshot(path):
                data,identity=snapshot(path)
                if defect=='source-identity' and path==source and len(calls)==2:
                    identity=dict(identity,inode=identity['inode']+1)
                return data,identity
            with self.subTest(defect=defect),patch.object(tool.matrix.runtime,'verify_hd_sources',source_check), \
                    patch.object(tool,'_prepared_file_snapshot',changed_snapshot),self.assertRaises(ValueError):self.verify(value)
            self.assertEqual(len(calls),2);self.assertEqual(len(value.build_calls),1)

    def test_reconstructed_identity_scopes_types_and_crlf_are_also_authenticated(self):
        for field in ('schema','recipe_revision','stage','profile','resolution','original_sha256',
                      'candidate_sha256','probe_sha256',*self.SCOPES):
            value=self.fixture();value.expected[field]=not self.SCOPES[field] if field in self.SCOPES else 'wrong'
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'builder identity'):self.verify(value)
        for defect in ('not-bytes','not-metadata','not-sources','not-text','lf-probe','lone-cr-probe'):
            value=self.fixture()
            if defect=='not-bytes':value.image=bytearray(value.image)
            elif defect=='not-metadata':value.expected=[]
            elif defect=='not-sources':value.expected['source_hashes']=[]
            elif defect=='not-text':value.text=b'not text'
            else:
                value.text=value.text.replace('\r\n','\n') if defect=='lf-probe' else value.text+'.echo lone CR\r.echo final\r\n'
                value.expected['probe_sha256']=hashlib.sha256(value.text.encode()).hexdigest()
            with self.subTest(defect=defect),self.assertRaisesRegex(ValueError,'builder (result|identity)'):self.verify(value)

    def test_final_audit_rejects_changed_bytes_or_identity_of_every_member_and_original(self):
        for field in ('exe','manifest','probe','original'):
            for same_bytes in (False,True):
                value=self.fixture();exe,built=self.verify(value);path=getattr(value,field)
                if same_bytes:self.replace_same_bytes(path)
                else:path.write_bytes(path.read_bytes()+b'changed after authentication')
                with self.subTest(field=field,same_bytes=same_bytes),self.assertRaisesRegex(ValueError,'changed after authentication'):
                    tool.audit_prepared_small_world(exe,built)

    def test_final_audit_binds_sources_and_retained_original_and_artifact_provenance(self):
        value=self.fixture();exe,built=self.verify(value)
        for field in ('source-hash','source-identity','original-hash','original-identity','artifact-identity',
                      'artifact-members','manifest-path','probe-hash'):
            changed=deepcopy(built);receipt=changed['prepared_small_world']
            if field=='source-hash':receipt['source_sha256'][value.builder.SOURCE]='0'*64
            elif field=='source-identity':receipt['source_identity'][value.builder.SOURCE]['inode']+=1
            elif field=='original-hash':receipt['original']['sha256']='0'*64
            elif field=='original-identity':receipt['original']['identity']['inode']+=1
            elif field=='artifact-identity':receipt['artifact_identity'][exe.name]['inode']+=1
            elif field=='artifact-members':receipt['artifact_sha256']['unbound.exe']='0'*64
            elif field=='manifest-path':receipt['candidate_manifest']['path']=str(value.root/'unrelated.json')
            else:receipt['probe']['sha256']='0'*64
            with self.subTest(field=field),self.assertRaises(ValueError):tool.audit_prepared_small_world(exe,changed)

    def test_final_audit_rejects_rehashed_manifest_case_hash_source_and_scope_substitutions(self):
        fields=('schema','recipe_revision','stage','profile','resolution','candidate_sha256','probe_sha256',
                'source_hashes',*self.SCOPES)
        for field in fields:
            value=self.fixture();exe,built=self.verify(value)
            if field=='source_hashes':value.metadata[field].pop(value.builder.SOURCE)
            elif field in self.SCOPES:value.metadata[field]=not self.SCOPES[field]
            else:value.metadata[field]='wrong'
            self.write(value)
            # Exercise the retained metadata/provenance binding after the artifact check.
            data,identity=tool._prepared_file_snapshot(value.manifest)
            digest=hashlib.sha256(data).hexdigest();receipt=built['prepared_small_world']
            receipt['artifact_sha256'][value.manifest.name]=digest
            receipt['artifact_identity'][value.manifest.name]=identity
            receipt['candidate_manifest']['sha256']=digest
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'retained manifest'):
                tool.audit_prepared_small_world(exe,built)

    def test_context_remains_six_fields_with_distinct_source_provenance_and_rejects_mixed_origins(self):
        import ordinary_map_input_plan as planner
        value=self.fixture();_,built=self.verify(value);context=tool.candidate_context(built)
        self.assertEqual(set(context),{'schema','sha256','stage','profile','resolution','layout'})
        self.assertEqual(context,dict(schema=planner.CANDIDATE_SCHEMA,sha256=tool.matrix.digest(value.exe),
            stage=value.case['stage'],profile=value.profile,resolution=value.resolution,layout=planner.LAYOUT))
        self.assertEqual(tool.candidate_sources(built),value.metadata['source_hashes'])
        planner.candidate_contract(context)
        for field in ('schema','stage','recipe_revision','profile','resolution','candidate_sha256'):
            changed=deepcopy(built);changed[field]='wrong'
            with self.subTest(field=field),self.assertRaises(ValueError):tool.candidate_context(changed)
        for field in ('schema','candidate_schema','stage','candidate_sha256','probe_executed','runtime_executed',
                      'manual_input_proof','promotion_ready'):
            changed=deepcopy(built);changed['prepared_small_world'][field]=True if field.endswith(('executed','proof','ready')) else 'wrong'
            with self.subTest(provenance=field),self.assertRaises(ValueError):tool.candidate_context(changed)
        for other in ('launcher_build','prepared_matrix'):
            changed=deepcopy(built);changed[other]={}
            with self.subTest(other=other),self.assertRaisesRegex(ValueError,'Ambiguous'):tool.candidate_context(changed)
            with self.assertRaisesRegex(ValueError,'Ambiguous'):tool.candidate_sources(changed)

    def test_authenticated_context_decodes_and_plans_exact_selection_and_movement_in_bounded_world(self):
        import ordinary_map_input_plan as planner
        from test_ordinary_map_observation import fixture,observe,select,put_stack
        for profile in self.PROFILES:
            for resolution in self.RESOLUTIONS:
                with self.subTest(profile=profile,resolution=resolution):
                    value=self.fixture(profile,resolution);_,built=self.verify(value);context=tool.candidate_context(built)
                    memory,_,identity,lease=fixture(world=(7,5),origin=(2,2),scroll=(0,0))
                    identity['candidate_sha256']=context['sha256'];lease['candidate_sha256']=context['sha256']
                    width,height=map(int,resolution.split('x'))
                    memory.pack(0x3000000,'HH',width,height);memory.pack(0x51D4C0,'HH',width,height)
                    memory.pack(0x523344,'4H',width-246,16,214,214)
                    case=(memory,context,identity,lease);initial=observe(case)[0]
                    plan=planner.plan_input(initial['snapshot'],context)
                    self.assertEqual(initial['receipt']['candidate'],context);self.assertEqual(plan['candidate'],context)
                    self.assertEqual(plan['selection']['tile'],[2,2]);self.assertEqual(plan['movement']['destination'],[3,2])
                    self.assertFalse(plan['runtime_executed']);self.assertFalse(plan['reachability_proven'])
                    self.assertTrue(all(0<=row['x']<7 and 0<=row['y']<5 for row in initial['snapshot']['tiles']))
                    before_select=observe(case,sequence=2)[0]['snapshot']
                    self.assertEqual(planner.revalidate_before_click(plan,before_select,'select')['point'],plan['selection']['point'])
                    select(memory);after_select=observe(case,sequence=3)[0]['snapshot']
                    self.assertTrue(planner.verify_selection(plan,before_select,after_select)['selection_state_transition'])
                    before_move=observe(case,sequence=4)[0]['snapshot'];planner.revalidate_before_click(plan,before_move,'move')
                    put_stack(memory,0x2000000,13,3,2,aps=(19,15))
                    memory.pack(0x2000000+556374+200*2+2*2,'H',65535)
                    after_move=observe(case,sequence=5)[0]['snapshot'];movement=planner.verify_movement(plan,before_move,after_move)
                    self.assertTrue(movement['movement_state_transition']);self.assertEqual(movement['charged_ap'],7)
                    wrong_charge=deepcopy(after_move);wrong_charge['stacks'][0]['slots'][0]['ap']+=1
                    with self.assertRaises(planner.PlanError):planner.verify_movement(plan,before_move,wrong_charge)
                    wrong_owner=deepcopy(initial['snapshot']);wrong_owner['context']['render_hook']=0x4617A0
                    with self.assertRaises(planner.PlanError):planner.plan_input(wrong_owner,context)
                    identity['candidate_sha256']='0'*64
                    with self.assertRaises(planner.PlanError):observe(case,sequence=6)

    def test_all_selectors_match_dry_run_and_hidden_case_without_changing_defaults(self):
        from types import SimpleNamespace
        from src.patcher import ordinary_castle_entry_matrix as parent_builder
        for profile in self.PROFILES:
            for resolution in self.RESOLUTIONS:
                expected=dict(schema='clash95_complete_small_world_candidate_v1',recipe_revision='complete_small_world_v1',
                    profile=profile,resolution=resolution,
                    stage=parent_builder.stage(profile).removesuffix('-validation')+'-smallworld-validation')
                args=SimpleNamespace(profile=profile,resolution=resolution,mode='hidden-controlled',
                    prepared_small_world_candidate=Path('artificial.exe'),prepared_matrix_candidate=None,
                    prepared_build=None,native_present_bounds=False)
                self.assertEqual(tool.candidate_case(args),expected)
                argv=['test','--prepared-small-world-candidate','artificial.exe','--profile',profile,'--resolution',resolution]
                with self.subTest(profile=profile,resolution=resolution),patch.object(sys,'argv',argv), \
                        patch.object(tool,'run',side_effect=AssertionError('no runtime')),redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(tool.main(),0)
                result=json.loads(output.getvalue());self.assertEqual(result['case'],expected);self.assertIs(result['executed'],False)
                self.assertEqual(result['actions'],['controlled-slot0-startup','measured-select','measured-one-cell-move'])
        with patch.object(sys,'argv',['test']),redirect_stdout(io.StringIO()) as output:self.assertEqual(tool.main(),0)
        self.assertEqual(json.loads(output.getvalue())['case'],tool.matrix.select_case('modalwidgets','1024x768'))

    def test_opt_in_conflicts_fail_in_both_dry_cli_and_hidden_selector(self):
        from types import SimpleNamespace
        args=SimpleNamespace(profile='modalwidgets',resolution='1920x1080',mode='hidden-controlled',
            prepared_small_world_candidate=Path('artificial.exe'),prepared_matrix_candidate=None,
            prepared_build=None,native_present_bounds=False)
        pairs=(('prepared_matrix_candidate',Path('matrix.exe'),['--prepared-matrix-candidate','matrix.exe']),
            ('prepared_build',Path('receipt.json'),['--prepared-build','receipt.json']),
            ('native_present_bounds',True,['--native-present-bounds']),
            ('mode','foreground-diagnostic',['--mode','foreground-diagnostic']),
            ('profile','classic',['--profile','classic']),('resolution','3840x2160',['--resolution','3840x2160']))
        argv=['test','--prepared-small-world-candidate','artificial.exe','--resolution','1920x1080']
        for field,replacement,extra in pairs:
            with self.subTest(field=field),self.assertRaises(ValueError):
                tool.candidate_case(SimpleNamespace(**dict(vars(args),**{field:replacement})))
            with patch.object(sys,'argv',argv+extra),patch.object(tool,'run',side_effect=AssertionError('no runtime')), \
                    redirect_stderr(io.StringIO()),self.assertRaises(SystemExit) as error:tool.main()
            self.assertEqual(error.exception.code,2)
        with patch.object(sys,'argv',argv+['--execute']),patch.object(tool,'run',side_effect=AssertionError('no runtime')), \
                redirect_stderr(io.StringIO()),self.assertRaises(SystemExit) as error:tool.main()
        self.assertEqual(error.exception.code,2)

    def test_hidden_wiring_and_receipts_keep_existing_native_acceptance_requirements(self):
        source=inspect.getsource(tool.run_hidden)
        for fragment in ('case=candidate_case(args)',
                         'prepared_small_world_candidate(args.prepared_small_world_candidate',
                         'candidate=candidate_context(built)','audit_prepared_small_world(exe,built)',
                         "report['passed']=hidden_success(report)"):
            self.assertIn(fragment,source)
        value=self.fixture();_,built=self.verify(value)
        report=HiddenAcceptanceTests.passing_report();report['candidate']=built
        self.assertTrue(tool.hidden_success(report))
        self.assertFalse(report['native_input_passed']);self.assertFalse(report['manual_input_proof']);self.assertFalse(report['promotion_ready'])
        for field in ('ordinary_controlled_input_passed','startup_retired_before_actions','sources_unchanged','candidate_unchanged'):
            changed=deepcopy(report);changed[field]=False
            with self.subTest(field=field):self.assertFalse(tool.hidden_success(changed))
        for index in (0,1):
            for field in ('passed','native_dispatch','state_transition'):
                changed=deepcopy(report);changed['actions'][index][field]=False if field=='passed' else {}
                with self.subTest(action=index,field=field):self.assertFalse(tool.hidden_success(changed))


class HiddenDiskReserveTests(unittest.TestCase):
    """Small artificial files and mocked native boundaries; never launch a host."""
    SCRATCH=128*1024**2
    TOTAL=1000*1024**2

    @classmethod
    def usage(cls,free):
        from types import SimpleNamespace
        return SimpleNamespace(total=cls.TOTAL,free=free,used=cls.TOTAL-free)

    def test_checkout_and_output_thresholds_are_strict_and_both_read_fresh(self):
        root=Path('artificial-checkout');output=Path('artificial-output')
        for volume in ('checkout','output'):
            for free in (self.TOTAL//10-1,self.TOTAL//10,self.TOTAL//10+1):
                readings=[self.usage(free if volume=='checkout' else self.TOTAL//2),
                          self.usage(free if volume=='output' else self.TOTAL//2)]
                with self.subTest(volume=volume,free=free),patch.object(tool.shutil,'disk_usage',side_effect=readings) as read:
                    if free<=self.TOTAL//10:
                        with self.assertRaisesRegex(ValueError,f'unit-phase: {volume} disk reserve failed') as error:
                            tool.require_hidden_disk_reserve(root,output,phase='unit-phase')
                        for detail in (str(root if volume=='checkout' else output),f'free={free}',
                                       f'total={self.TOTAL}','required_bytes=0'):
                            self.assertIn(detail,str(error.exception))
                    else:tool.require_hidden_disk_reserve(root,output,phase='unit-phase')
                    self.assertEqual([call.args[0] for call in read.call_args_list],[root,output])

    def test_exact_aggregate_budget_equality_fails_and_one_byte_above_passes(self):
        from types import SimpleNamespace
        # Integers above binary64 precision prevent a floating-point approximation from passing.
        total=10*(2**60+123);runtime=37;scratch=self.SCRATCH
        for extra in (0,1):
            free=total//10+runtime+scratch+extra
            readings=[SimpleNamespace(total=total,free=total//2),SimpleNamespace(total=total,free=free)]
            with self.subTest(extra=extra),patch.object(tool.shutil,'disk_usage',side_effect=readings) as read:
                if extra==0:
                    with self.assertRaisesRegex(ValueError,'budget-phase: output disk reserve failed') as error:
                        tool.require_hidden_disk_reserve('checkout','output',runtime_bytes=runtime,
                            scratch_bytes=scratch,phase='budget-phase')
                    self.assertIn(f'required_bytes={runtime+scratch}',str(error.exception))
                else:tool.require_hidden_disk_reserve('checkout','output',runtime_bytes=runtime,
                    scratch_bytes=scratch,phase='budget-phase')
                self.assertEqual(read.call_count,2)

    def test_budget_types_and_negative_values_fail_before_disk_reads(self):
        for key in ('runtime_bytes','scratch_bytes'):
            for invalid in (-1,True,False,1.0,'1',None):
                with self.subTest(field=key,value=invalid),patch.object(tool.shutil,'disk_usage') as read, \
                        self.assertRaisesRegex(ValueError,'invalid disk budget'):
                    tool.require_hidden_disk_reserve('checkout','output',phase='invalid-phase',**{key:invalid})
                read.assert_not_called()

    def test_repeated_helper_checks_do_not_cache_either_volume(self):
        for failed_volume in ('checkout','output'):
            healthy=self.usage(self.TOTAL//2);low=self.usage(self.TOTAL//10)
            readings=[healthy,healthy,low if failed_volume=='checkout' else healthy,
                      low if failed_volume=='output' else healthy]
            with self.subTest(volume=failed_volume),patch.object(tool.shutil,'disk_usage',side_effect=readings) as read:
                tool.require_hidden_disk_reserve('checkout','output',phase='first')
                with self.assertRaisesRegex(ValueError,f'second: {failed_volume} disk reserve failed'):
                    tool.require_hidden_disk_reserve('checkout','output',phase='second')
                self.assertEqual([call.args[0] for call in read.call_args_list],['checkout','output']*2)

    def fixture(self,*,drop_at=None,failed_volume='output',remaining_headroom=False,projected_failure=False,retain_raw=False):
        from types import SimpleNamespace
        temporary=tempfile.TemporaryDirectory(prefix='clash-hidden-disk-fixture-')
        self.addCleanup(temporary.cleanup)
        root=Path(temporary.name).resolve();checkout=root/'checkout';checkout.mkdir()
        allowed=root/'ClashTests';allowed.mkdir();assets=root/'assets';assets.mkdir()
        original=assets/'clash95.exe';original.write_bytes(b'Artificial original; never executable')
        source_names=next(ast.literal_eval(node.value) for node in ast.walk(ast.parse(inspect.getsource(tool.run_hidden)))
            if isinstance(node,ast.Assign) and any(isinstance(target,ast.Name) and target.id=='source_names'
                                                   for target in node.targets))
        if retain_raw:
            import ordinary_map_read_replay as raw
            source_names+=tuple(name for name in raw.SOURCE_PATHS if name not in source_names)
        for name in (*source_names,'src/ddraw_surfdump_proxy/ddraw_surfdump_proxy.cpp'):
            path=checkout/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'Artificial frozen source '+name.encode())
        manifest=root/'assets.json';manifest.write_text(json.dumps(dict(runtime=dict(empty_directories=[]))),encoding='utf-8')
        proxy=root/'proxy.dll';proxy.write_bytes(b'Artificial proxy; never loaded')
        proxy.with_name('ddraw_surfdump_proxy.build.json').write_text(json.dumps(dict(
            generated_by='clash-hd-surface-dump-proxy',output_sha256=tool.matrix.digest(proxy),
            source_sha256=tool.matrix.digest(checkout/'src/ddraw_surfdump_proxy/ddraw_surfdump_proxy.cpp'))),encoding='utf-8')
        exe=root/'candidate.exe';exe.write_bytes(b'Artificial candidate; never executable')
        case=tool.small_world_candidate_case('modalwidgets','1920x1080')
        built=dict(case,candidate_sha256=tool.matrix.digest(exe),prepared_small_world=dict(
            schema=tool.PREPARED_SMALL_WORLD_SCHEMA,candidate_schema=case['schema'],
            **{key:case[key] for key in ('profile','resolution','stage','recipe_revision')},
            candidate_sha256=tool.matrix.digest(exe),source_sha256={},probe_executed=False,
            runtime_executed=False,manual_input_proof=False,promotion_ready=False))
        args=SimpleNamespace(profile='modalwidgets',resolution='1920x1080',mode='hidden-controlled',
            runtime=assets,out=allowed/'fresh-run',manifest=manifest,proxy=proxy,
            prepared_small_world_candidate=exe,prepared_matrix_candidate=None,prepared_build=None,
            native_present_bounds=False,retain_raw_observations=retain_raw,
            approval_text='Artificial orchestration fixture; no runtime approval claim')
        baseline={original.name:dict(bytes=original.stat().st_size,sha256=tool.matrix.digest(original))}
        return SimpleNamespace(root=root,checkout=checkout,allowed=allowed,args=args,exe=exe,built=built,
            baseline=baseline,drop_at=drop_at,failed_volume=failed_volume,remaining_headroom=remaining_headroom,
            projected_failure=projected_failure,
            current_stage='initial',guard_calls=[],disk_reads=[],runtime_copies=[])

    def run_fixture(self,value):
        from types import SimpleNamespace
        import ordinary_map_pause_client as pause
        import owned_hidden_process as hidden
        real_path=tool.Path;copy2=tool.shutil.copy2;guard=tool.require_hidden_disk_reserve
        def path(name):
            return value.allowed if str(name)=='C:/ClashTests' else real_path(name)
        def disk_usage(location):
            label='checkout' if location==value.checkout else 'output'
            value.disk_reads.append((value.current_phase,label,location))
            free=self.TOTAL//2
            if value.current_stage==value.drop_at and label==value.failed_volume:
                free=self.TOTAL//10
                if value.projected_failure:
                    runtime=0 if value.current_stage=='copy' else sum(row['bytes'] for row in value.baseline.values())
                    free+=self.SCRATCH+runtime
            elif value.remaining_headroom and value.current_stage=='copy' and label=='output':
                free=self.TOTAL//10+self.SCRATCH+1
            return self.usage(free)
        def checkpoint(root,output,**kwargs):
            value.current_phase=kwargs['phase'];value.guard_calls.append((root,output,dict(kwargs)))
            return guard(root,output,**kwargs)
        def verify_assets(reference,manifest):
            if reference==value.args.runtime:value.current_stage='baseline' if value.current_stage=='initial' else value.current_stage
            return deepcopy(value.baseline)
        def authenticate(*args,**kwargs):
            value.current_stage='authentication';return value.exe,deepcopy(value.built)
        def compile_harness(output):
            value.current_stage='compile'
            engine=output/'engine.exe';engine.write_bytes(b'Artificial engine; never executable')
            (output/'real-exe-engine.cpp').write_bytes(b'Artificial generated compiler input')
            return engine
        def copytree(reference,work):
            work.mkdir()
            for item in reference.iterdir():(work/item.name).write_bytes(item.read_bytes())
            value.current_stage='copy';return work
        def track_copy(source,destination,*args,**kwargs):
            if Path(destination).is_relative_to(value.args.out/'work'):
                value.runtime_copies.append((Path(source),Path(destination)))
            return copy2(source,destination,*args,**kwargs)
        with ExitStack() as stack:
            stack.enter_context(patch.object(tool,'os',SimpleNamespace(name='nt',environ={})))
            stack.enter_context(patch.object(tool,'Path',side_effect=path))
            stack.enter_context(patch.object(tool.matrix,'ROOT',value.checkout))
            stack.enter_context(patch.object(pause,'checked_directory',side_effect=lambda directory:directory.resolve()))
            stack.enter_context(patch.object(pause,'prepare_control',side_effect=lambda directory:directory.mkdir()))
            stack.enter_context(patch.object(tool.subprocess,'check_output',return_value='a'*40+'\n'))
            stack.enter_context(patch.object(tool.owned,'verify_assets',side_effect=verify_assets))
            value.authenticate=stack.enter_context(patch.object(tool,'prepared_small_world_candidate',side_effect=authenticate))
            stack.enter_context(patch.object(tool,'native_phase_source',return_value='Artificial compiler input'))
            value.compile=stack.enter_context(patch.object(tool.matrix.runtime,'compile_harness',side_effect=compile_harness))
            value.copytree=stack.enter_context(patch.object(tool.shutil,'copytree',side_effect=copytree))
            stack.enter_context(patch.object(tool.shutil,'copy2',side_effect=track_copy))
            value.host=stack.enter_context(patch.object(hidden,'OwnedHiddenProcess',side_effect=RuntimeError(
                'Fixture stopped before native host creation')))
            stack.enter_context(patch.object(tool,'require_hidden_disk_reserve',side_effect=checkpoint))
            stack.enter_context(patch.object(tool.shutil,'disk_usage',side_effect=disk_usage))
            stack.enter_context(patch.object(tool.matrix.runtime,'render',return_value=[]))
            stack.enter_context(patch.object(tool.matrix.runtime,'verify_hd_sources'))
            stack.enter_context(patch.object(tool,'audit_prepared_small_world'))
            if value.args.retain_raw_observations:
                import ordinary_map_read_replay as raw
                stack.enter_context(patch.object(raw,'ROOT',value.checkout))
                stack.enter_context(patch.object(tool,'raw_observation_context',return_value={}))
                stack.enter_context(patch.object(tool,'audit_raw_observation_context'))
            stack.enter_context(patch.object(tool.matrix.runtime,'ORIGINAL_SHA256',value.baseline['clash95.exe']['sha256']))
            return tool.run_hidden(value.args)

    def test_opt_in_adds_exactly32mib_to_every_output_assets_compile_copy_launch_guard(self):
        value=self.fixture(retain_raw=True)
        report=self.run_fixture(value)
        self.assertTrue(report['raw_observation_retention_requested'])
        self.assertEqual(len(value.guard_calls),5)
        self.assertTrue(all(row[2]['scratch_bytes']==tool.RAW_OBSERVATION_SCRATCH for row in value.guard_calls))
        self.assertEqual(tool.RAW_OBSERVATION_SCRATCH,self.SCRATCH+32*1024**2)
        value.host.assert_called_once()
        low=self.fixture(retain_raw=True,drop_at='initial',projected_failure=True)
        with self.assertRaisesRegex(ValueError,'before-output-directory: output disk reserve failed'):
            self.run_fixture(low)
        self.assertFalse(low.args.out.exists());low.host.assert_not_called()

    def assert_failed_checkpoint(self,value,report,phase,*,authentication,compile,copies):
        self.assertFalse(report['passed']);self.assertFalse(report['ordinary_controlled_input_passed'])
        self.assertFalse(report['native_input_passed']);self.assertFalse(report['manual_input_proof'])
        self.assertTrue(any(f'{phase}: {value.failed_volume} disk reserve failed' in row for row in report['errors']))
        self.assertEqual(value.authenticate.call_count,authentication);self.assertEqual(value.compile.call_count,compile)
        self.assertEqual(value.copytree.call_count,copies);value.host.assert_not_called()
        stored=json.loads((value.args.out/'playability.json').read_text(encoding='utf-8'))
        self.assertEqual(stored,report)
        self.assertEqual(len(value.disk_reads),2*len(value.guard_calls))

    def test_initial_checkout_or_output_failure_creates_no_run_directory(self):
        for volume in ('checkout','output'):
            value=self.fixture(drop_at='initial',failed_volume=volume)
            with self.subTest(volume=volume),self.assertRaisesRegex(ValueError,
                    f'before-output-directory: {volume} disk reserve failed'):
                self.run_fixture(value)
            self.assertFalse(value.args.out.exists());value.authenticate.assert_not_called()
            value.compile.assert_not_called();value.copytree.assert_not_called();value.host.assert_not_called()
            self.assertEqual([row[1] for row in value.disk_reads],['checkout','output'])

    def test_verified_assets_space_drop_stops_before_authentication(self):
        value=self.fixture(drop_at='baseline');report=self.run_fixture(value)
        self.assert_failed_checkpoint(value,report,'verified-runtime-assets',authentication=0,compile=0,copies=0)
        self.assertFalse((value.args.out/'work').exists())

    def test_space_drop_during_authentication_stops_compile_copy_and_host_for_either_volume(self):
        for volume in ('checkout','output'):
            value=self.fixture(drop_at='authentication',failed_volume=volume);report=self.run_fixture(value)
            with self.subTest(volume=volume):
                self.assert_failed_checkpoint(value,report,'before-harness-compile',authentication=1,compile=0,copies=0)
                self.assertEqual(value.runtime_copies,[]);self.assertFalse((value.args.out/'work').exists())

    def test_space_drop_during_compile_stops_runtime_copy_and_host(self):
        value=self.fixture(drop_at='compile');report=self.run_fixture(value)
        self.assert_failed_checkpoint(value,report,'before-runtime-copy',authentication=1,compile=1,copies=0)
        self.assertEqual(value.runtime_copies,[]);self.assertFalse((value.args.out/'work').exists())

    def test_space_drop_during_runtime_copy_stops_host_creation(self):
        value=self.fixture(drop_at='copy');report=self.run_fixture(value)
        self.assert_failed_checkpoint(value,report,'before-owned-launch',authentication=1,compile=1,copies=1)
        self.assertEqual(len(value.runtime_copies),2)

    def test_projected_budget_breach_stops_each_later_boundary_despite_raw_free_above_ten_percent(self):
        for stage,phase,compile,copies in (
                ('authentication','before-harness-compile',0,0),
                ('compile','before-runtime-copy',1,0),('copy','before-owned-launch',1,1)):
            value=self.fixture(drop_at=stage,projected_failure=True);report=self.run_fixture(value)
            with self.subTest(stage=stage):
                self.assert_failed_checkpoint(value,report,phase,authentication=1,compile=compile,copies=copies)
                budget=self.SCRATCH+(0 if stage=='copy' else sum(row['bytes'] for row in value.baseline.values()))
                self.assertTrue(any(f'free={self.TOTAL//10+budget}' in row and f'required_bytes={budget}' in row
                                    for row in report['errors']))

    def test_prelaunch_uses_only_remaining_scratch_and_reaches_mock_boundary_one_byte_above(self):
        value=self.fixture(remaining_headroom=True);report=self.run_fixture(value)
        self.assertEqual(value.authenticate.call_count,1);self.assertEqual(value.compile.call_count,1)
        self.assertEqual(value.copytree.call_count,1);self.assertEqual(value.host.call_count,1)
        self.assertEqual(report['errors'],['RuntimeError: Fixture stopped before native host creation'])
        self.assertFalse(report['passed']);self.assertFalse(report['ordinary_controlled_input_passed'])
        phases=[row[2]['phase'] for row in value.guard_calls]
        self.assertEqual(phases,['before-output-directory','verified-runtime-assets','before-harness-compile',
                                 'before-runtime-copy','before-owned-launch'])
        runtime=sum(row['bytes'] for row in value.baseline.values())
        budgets=[(row[2].get('runtime_bytes',0),row[2].get('scratch_bytes',0)) for row in value.guard_calls]
        self.assertEqual(budgets,[(0,0),(runtime,self.SCRATCH),(runtime,self.SCRATCH),
                                 (runtime,self.SCRATCH),(0,self.SCRATCH)])
        self.assertEqual([row[1] for row in value.disk_reads],['checkout','output']*5)
        self.assertEqual(value.guard_calls[0][1],value.args.out.parent)
        self.assertTrue(all(row[1]==value.args.out for row in value.guard_calls[1:]))


class MeasuredActionsTests(unittest.TestCase):
    def setUp(self):
        self.new_case()

    def new_case(self):
        import ordinary_map_input_plan as planner
        from test_ordinary_map_input_plan import fixture,selected,moved
        from test_ordinary_map_phase_client import FakeHost
        temporary=tempfile.TemporaryDirectory(prefix='clash-measured-driver-')
        self.addCleanup(temporary.cleanup)
        self.out=Path(temporary.name)
        self.candidate,self.initial=fixture()
        self.states=[deepcopy(self.initial),deepcopy(self.initial),selected(self.initial,3),
                     selected(self.initial,4),moved(self.initial,5)]
        self.host=FakeHost(self.out/'control',identity=self.initial['identity'])
        self.peer=self.host.client()
        self.report=dict(errors=[],ordinary_controlled_input_passed=False)
        self.events=[];self.observations=[];self.observation_error_at=None;self.release_error=None
        self.planner=planner

    def run_actions(self,*,retain_raw=False):
        import ordinary_map_observation as decoder
        original_revalidate=self.planner.revalidate_before_click
        original_click=self.peer.click
        original_release=self.peer.release
        def unused_read(address,size):
            raise AssertionError('This driver fixture supplies decoded synthetic states, not native memory')
        def observe(read_exact,**kwargs):
            self.assertIs(read_exact,unused_read)
            self.assertEqual(kwargs['identity'],self.peer.identity)
            self.assertEqual(kwargs['candidate'],self.candidate)
            kwargs['check_lease'](kwargs['lease'])
            sequence=kwargs['sequence']
            lease=deepcopy(kwargs['lease'])
            self.events.append(('observe',sequence,lease['lease_id']))
            self.observations.append(dict(sequence=sequence,lease=lease,indices=kwargs['stack_indices']))
            if sequence==self.observation_error_at:raise decoder.ObservationError('fixture read failed')
            snapshot=deepcopy(self.states[sequence-1]);snapshot['sequence']=sequence
            return dict(snapshot=snapshot,receipt=dict(observation_sha256=self.planner.digest(snapshot),
                                                       lease=lease,read_calls=17))
        def revalidate(plan,before,action):
            result=original_revalidate(plan,before,action)
            self.events.append(('revalidate',action,before['sequence'],self.peer._active['lease_id']))
            return result
        def click(lease,point,binding):
            self.peer.check_lease(lease)
            self.assertEqual(self.events[-1][0],'revalidate')
            self.assertEqual(self.events[-1][-1],lease['lease_id'])
            self.events.append(('click',tuple(point),lease['lease_id']))
            return original_click(lease,point,binding)
        def release(lease):
            self.events.append(('release',lease['lease_id']))
            if self.release_error:raise self.release_error
            return original_release(lease)
        def raw_capture(read_exact,**kwargs):
            self.raw_captures.append(deepcopy({key:value for key,value in kwargs.items() if key!='check_lease'}))
            value=observe(read_exact,**{key:kwargs[key] for key in
                ('candidate','identity','sequence','lease','check_lease','stack_indices')})
            if getattr(self,'phase_change_at',None)==kwargs['sequence']:
                self.host.data['capture_index']+=1
                self.host.publish()
            return dict(observation=value,raw_capture=dict(events=[]))
        def retain(out,name,context,binding,report,**kwargs):
            self.raw_retained.append(dict(name=name,binding=deepcopy(binding),arguments=deepcopy(kwargs)))
            return dict(raw_replay_passed=True,passed=False)
        with ExitStack() as scope:
            scope.enter_context(patch.object(decoder,'observe',side_effect=observe))
            scope.enter_context(patch.object(self.planner,'revalidate_before_click',side_effect=revalidate))
            self.clicked=scope.enter_context(patch.object(self.peer,'click',side_effect=click))
            self.released=scope.enter_context(patch.object(self.peer,'release',side_effect=release))
            scope.enter_context(redirect_stdout(io.StringIO()))
            if retain_raw:
                import ordinary_map_read_replay as raw
                self.raw_captures=[];self.raw_retained=[]
                context=dict(candidate=deepcopy(self.candidate),canonical_probe_sha256='e'*64,
                             source_hashes=raw.current_source_hashes(),candidate_sources={},artifacts={})
                scope.enter_context(patch.object(raw,'capture_observation',side_effect=raw_capture))
                scope.enter_context(patch.object(tool,'audit_raw_observation_context',
                    side_effect=getattr(self,'raw_audit_error',None)))
                scope.enter_context(patch.object(tool,'retain_raw_observation',side_effect=retain))
                tool.measured_actions(self.peer,unused_read,self.candidate,self.out,self.report,raw_context=context)
            else:tool.measured_actions(self.peer,unused_read,self.candidate,self.out,self.report)

    def test_opt_in_keeps_same_actions_and_binds_all_five_held_observations(self):
        self.run_actions(retain_raw=True)
        self.assertTrue(self.report['ordinary_controlled_input_passed'])
        self.assertEqual(len(self.raw_captures),5);self.assertEqual(len(self.raw_retained),5)
        self.assertEqual([row['name'] for row in self.raw_retained],
            ['map-before-plan','map-before-select','map-after-select','map-before-move','map-after-move'])
        for captured,row in zip(self.raw_captures,self.raw_retained):
            self.assertEqual(captured['phase'],row['binding']['phase'])
            self.assertEqual(captured['lease'],row['binding']['lease'])
            self.assertEqual(captured['identity'],self.initial['identity'])
            self.assertEqual(captured['canonical_probe_sha256'],'e'*64)
            self.assertNotIn('native_phase',row['arguments']['captured']['observation'])
        self.assertEqual([row[3] for row in self.host.requests],['acquire','click','click','release'])

    def test_opt_in_source_failure_retains_partial_before_any_click(self):
        self.raw_audit_error=ValueError('Frozen source changed')
        with self.assertRaisesRegex(ValueError,'Frozen source changed'):self.run_actions(retain_raw=True)
        self.clicked.assert_not_called();self.released.assert_called_once()
        self.assertFalse(self.report['ordinary_controlled_input_passed'])
        self.assertEqual(self.raw_retained[0]['name'],'map-before-plan')
        self.assertFalse(self.raw_retained[0]['arguments']['partial']['observation_complete'])

    def test_opt_in_phase_change_retains_reads_as_partial_and_stops_selection(self):
        self.phase_change_at=1
        with self.assertRaisesRegex(ValueError,'Held native phase changed'):self.run_actions(retain_raw=True)
        self.clicked.assert_not_called();self.released.assert_called_once()
        self.assertIn('partial',self.raw_retained[0]['arguments'])

    def test_opt_in_failed_successor_read_still_releases_only_current_lease(self):
        self.observation_error_at=3
        with self.assertRaisesRegex(Exception,'fixture read failed'):self.run_actions(retain_raw=True)
        self.assertEqual(self.clicked.call_count,1)
        self.assertEqual(self.raw_retained[-1]['name'],'map-after-select')
        self.assertIn('partial',self.raw_retained[-1]['arguments'])
        self.assertEqual(self.released.call_args.args[0]['lease_id'],self.raw_retained[-1]['binding']['lease']['lease_id'])

    def test_real_planner_transitions_commit_only_after_same_held_lease_revalidation(self):
        self.run_actions()
        self.assertTrue(self.report['ordinary_controlled_input_passed'])
        self.assertEqual([row['name'] for row in self.report['actions']],['select','move'])
        self.assertTrue(self.report['actions'][0]['state_transition']['selection_state_transition'])
        self.assertTrue(self.report['actions'][1]['state_transition']['movement_state_transition'])
        self.assertTrue(all(row['native_dispatch']['passed'] for row in self.report['actions']))
        leases=[row['lease']['lease_id'] for row in self.observations]
        self.assertEqual(leases[0],leases[1]);self.assertEqual(leases[2],leases[3])
        self.assertEqual(len(set(leases)),3)
        self.assertEqual([row['sequence'] for row in self.observations],[1,2,3,4,5])
        self.assertIsNone(self.observations[0]['indices'])
        self.assertTrue(all(row['indices']==(13,) for row in self.observations[1:]))
        self.assertEqual([call.args[1] for call in self.clicked.call_args_list],[[256,240],[320,240]])
        self.assertEqual([row[3] for row in self.host.requests],['acquire','click','click','release'])
        self.released.assert_called_once()
        self.assertEqual(self.released.call_args.args[0]['lease_id'],leases[-1])
        for row in self.report['observations']:
            self.assertEqual(tool.matrix.digest(Path(row['path'])),row['sha256'])

    def test_stale_preselection_read_prevents_any_click_and_releases_initial_lease(self):
        self.states[1]['world']['scroll_x']+=1
        with self.assertRaises(self.planner.PlanError):self.run_actions()
        self.clicked.assert_not_called();self.released.assert_called_once()
        self.assertFalse(self.report['ordinary_controlled_input_passed'])
        self.assertEqual(self.report['actions'],[])
        self.assertEqual(self.host.data['status'],'released')

    def test_changed_premove_ap_stops_before_second_click(self):
        self.states[3]['stacks'][0]['slots'][0]['ap']-=1
        with self.assertRaises(self.planner.PlanError):self.run_actions()
        self.assertEqual(self.clicked.call_count,1)
        self.assertEqual([row['name'] for row in self.report['actions']],['select'])
        self.assertTrue(self.report['actions'][0]['passed'])
        self.assertFalse(self.report['ordinary_controlled_input_passed'])
        self.released.assert_called_once()

    def test_native_call_receipt_cannot_replace_an_actual_selection_change(self):
        self.states[2]=deepcopy(self.initial)
        with self.assertRaises(self.planner.PlanError):self.run_actions()
        self.assertEqual(self.clicked.call_count,1)
        row=self.report['actions'][0]
        self.assertTrue(row['native_dispatch']['passed'])
        self.assertFalse(row['passed']);self.assertNotIn('state_transition',row)
        self.released.assert_called_once()

    def test_selecting_a_different_army_is_not_the_planned_selection(self):
        state=self.states[2]
        state['context'].update(selected_stack=14,panel_stack=14,
                                active_stack=state['context']['game_data']+147174+725*14)
        with self.assertRaises(self.planner.PlanError):self.run_actions()
        self.assertEqual(self.clicked.call_count,1)
        self.assertFalse(self.report['actions'][0]['passed'])
        self.released.assert_called_once()

    def test_ordinary_dispatch_cannot_reuse_the_previous_index_contract_of_408030(self):
        # The state-only planner also supports native 408030, which preserves
        # previous_stack. This driver observes 4084A0 and must require its store
        # of the old selected index (-1 here), despite an otherwise valid state.
        for state in self.states:state['context']['previous_stack']=7
        self.states[1]['sequence']=2
        plan=self.planner.plan_input(self.states[0],self.candidate)
        self.assertTrue(self.planner.verify_selection(plan,self.states[1],self.states[2])['selection_state_transition'])
        with self.assertRaises(self.planner.PlanError):self.run_actions()
        self.assertEqual(self.clicked.call_count,1)
        row=self.report['actions'][0]
        self.assertTrue(row['native_dispatch']['passed'])
        self.assertFalse(row['passed']);self.assertNotIn('state_transition',row)
        self.assertFalse(self.report['ordinary_controlled_input_passed'])
        self.released.assert_called_once()

    def test_movement_requires_both_occupancies_every_ap_charge_coordinates_and_queue(self):
        mutations=(lambda s:s['tiles'][0].update(occupant=13),
                   lambda s:s['tiles'][1].update(occupant=65535),
                   lambda s:s['stacks'][0]['slots'][1].update(ap=22),
                   lambda s:s['stacks'][0].update(x=10),
                   lambda s:s['stacks'][0].update(queue_count=1))
        for index,mutation in enumerate(mutations):
            if index:self.new_case()
            mutation(self.states[4])
            with self.subTest(defect=index),self.assertRaises(self.planner.PlanError):self.run_actions()
            self.assertEqual(self.clicked.call_count,2)
            self.assertTrue(self.report['actions'][0]['passed'])
            self.assertFalse(self.report['actions'][1]['passed'])
            self.assertFalse(self.report['ordinary_controlled_input_passed'])
            self.released.assert_called_once()

    def test_false_native_predicate_rejects_even_if_decoded_selection_looks_correct(self):
        def reject(data):
            if data['status']=='held' and data['phase']=='predispatch-after':data['predicate_value']=0
        self.host.publish_hook=reject
        from ordinary_map_pause_client import LeaseError
        with self.assertRaisesRegex(LeaseError,'not accepted'):self.run_actions()
        self.assertEqual(self.clicked.call_count,1)
        self.assertFalse(self.report['actions'][0]['passed'])
        self.assertNotIn('state_transition',self.report['actions'][0])
        self.released.assert_called_once()

    def test_failed_after_read_releases_the_successor_not_the_consumed_lease(self):
        import ordinary_map_observation as decoder
        self.observation_error_at=3
        with self.assertRaisesRegex(decoder.ObservationError,'fixture read failed'):self.run_actions()
        self.released.assert_called_once()
        released=self.released.call_args.args[0]['lease_id']
        self.assertNotEqual(released,self.observations[0]['lease']['lease_id'])
        self.assertEqual(released,self.observations[-1]['lease']['lease_id'])
        self.assertEqual(self.host.data['status'],'released')

    def test_failed_consumed_click_never_releases_the_old_lease(self):
        from ordinary_map_pause_client import LeaseError
        def fail():raise LeaseError('fixture transport failed after consumption')
        self.host.executing_hook=fail
        with self.assertRaisesRegex(LeaseError,'after consumption'):self.run_actions()
        self.assertTrue(self.peer._poisoned);self.assertIsNone(self.peer._active)
        self.released.assert_not_called()
        self.assertEqual([row[3] for row in self.host.requests],['acquire','click'])
        self.assertFalse(self.report['ordinary_controlled_input_passed'])

    def test_release_failure_is_retained_and_prevents_hidden_acceptance(self):
        from ordinary_map_pause_client import LeaseError
        self.release_error=LeaseError('fixture release failed')
        self.run_actions()
        self.assertTrue(self.report['ordinary_controlled_input_passed'])
        self.assertEqual(self.report['errors'],['Phase release: fixture release failed'])
        self.assertFalse(tool.hidden_success(self.report))
        self.assertTrue(self.report['phase_receipts'])

    def test_poll_diagnostics_bind_the_actual_phase_client_receipt(self):
        from test_ordinary_map_input_poll_trace import epoch_records,log
        self.run_actions()
        receipt=self.report['phase_receipts'][0]
        identity={name:receipt[name] for name in ('pid','creation_filetime','image_base',
                                                'controller_sha256','session_id')}
        identity['tid']=receipt['primary_tid']
        report=tool.mouse_poll_diagnostics(log(epoch_records(identity=identity,hresult=0x8007001E)),
                                           self.report['phase_receipts'])
        self.assertTrue(report['complete'],report['errors'])
        self.assertEqual(report['expected_identity'],identity)
        self.assertEqual(report['completed_failed_hresult_count'],1)
        self.assertFalse(report['gameplay_proof'])
        self.assertFalse(report['manual_input_proof'])
        self.assertFalse(report['promotion_ready'])

    def test_poll_records_cannot_rebind_phase_process_thread_controller_or_session(self):
        from test_ordinary_map_input_poll_trace import epoch_records,log
        self.run_actions()
        receipt=self.report['phase_receipts'][0]
        identity={name:receipt[name] for name in ('pid','creation_filetime','image_base',
                                                'controller_sha256','session_id')}
        identity['tid']=receipt['primary_tid']
        for name,value in (('pid',identity['pid']+1),('tid',identity['tid']+1),
                           ('creation_filetime',identity['creation_filetime']+1),
                           ('image_base',identity['image_base']+0x10000),
                           ('controller_sha256','d'*64),('session_id','e'*32)):
            changed=dict(identity,**{name:value})
            report=tool.mouse_poll_diagnostics(log(epoch_records(identity=changed)),
                                               self.report['phase_receipts'])
            with self.subTest(field=name):
                self.assertFalse(report['complete'])
                self.assertTrue(any('identity differs' in error for error in report['errors']))
        with self.assertRaisesRegex(ValueError,'no authenticated phase identity'):
            tool.mouse_poll_diagnostics(log(epoch_records(identity=identity)),[])

    def test_missing_poll_records_or_complete_diagnostics_do_not_replace_gameplay_gates(self):
        from test_ordinary_map_input_poll_trace import epoch_records,log
        self.run_actions()
        receipts=self.report['phase_receipts']
        empty=tool.mouse_poll_diagnostics('REAL_PHASE_HUMAN diagnostic only\n',receipts)
        self.assertFalse(empty['complete'])
        self.assertEqual(empty['completed_polls'],0)
        receipt=receipts[0]
        identity={name:receipt[name] for name in ('pid','creation_filetime','image_base',
                                                'controller_sha256','session_id')}
        identity['tid']=receipt['primary_tid']
        measured=tool.mouse_poll_diagnostics(log(epoch_records(identity=identity)),receipts)
        self.assertTrue(measured['complete'])
        candidate=HiddenAcceptanceTests.passing_report()
        candidate.update(mouse_poll_trace=measured,ordinary_controlled_input_passed=False)
        self.assertFalse(tool.hidden_success(candidate))


class RawObservationRetentionTests(unittest.TestCase):
    def setUp(self):
        import ordinary_map_read_replay as raw
        self.raw=raw
        temporary=tempfile.TemporaryDirectory(prefix='clash-raw-retention-fixture-')
        self.addCleanup(temporary.cleanup)
        self.out=Path(temporary.name).resolve()
        guard=patch.object(tool,'require_hidden_disk_reserve')
        self.guard=guard.start();self.addCleanup(guard.stop)

    def bundle(self):
        from test_ordinary_map_input_plan import fixture
        candidate,_=fixture()
        case=tool.matrix_candidate_case(candidate['profile'],candidate['resolution'])
        candidate['stage']=case['stage']
        exe=self.out/'synthetic.exe';exe.write_bytes(b'Synthetic source fixture; never executable')
        candidate['sha256']=tool.matrix.digest(exe)
        probe=exe.with_suffix('.cdb');probe.write_bytes(b'Synthetic canonical probe; never executed\r\n')
        sources={}
        metadata=dict(case,candidate_sha256=candidate['sha256'],source_hashes=sources,
            probe_sha256=tool.matrix.digest(probe))
        manifest=exe.with_suffix('.candidate.json');manifest.write_text(json.dumps(metadata),encoding='utf-8')
        built=dict(case,candidate_sha256=candidate['sha256'],prepared_matrix=dict(
                schema=tool.PREPARED_MATRIX_SCHEMA,candidate_schema=case['schema'],
                **{key:case[key] for key in ('profile','resolution','stage','recipe_revision')},
                candidate_sha256=candidate['sha256'],source_sha256=sources,
                candidate_manifest=dict(path=str(manifest),sha256=tool.matrix.digest(manifest)),
                artifact_sha256={path.name:tool.matrix.digest(path) for path in (exe,manifest,probe)}))
        return exe,built,metadata

    def capture(self):
        from test_ordinary_map_read_replay import captured
        value=captured()[3]
        context=dict(candidate=value['raw_capture']['binding']['candidate'],candidate_sources={},
            canonical_probe_sha256=value['raw_capture']['binding']['canonical_probe_sha256'],
            source_hashes=value['raw_capture']['binding']['source_hashes'],artifacts={})
        return value,context,deepcopy(value['raw_capture']['binding'])

    def test_probe_context_uses_actual_candidate_bundle_and_seven_loaded_source_hashes(self):
        exe,built,_=self.bundle()
        with patch.object(tool.matrix.runtime,'verify_hd_sources'):
            context=tool.raw_observation_context(exe,built)
        self.assertEqual(context['candidate']['sha256'],tool.matrix.digest(exe))
        self.assertEqual(context['canonical_probe_sha256'],tool.matrix.digest(exe.with_suffix('.cdb')))
        self.assertEqual(set(context['source_hashes']),set(self.raw.SOURCE_PATHS))
        self.assertEqual(len(context['artifacts']),3)

    def test_rehashed_wrong_probe_metadata_source_and_candidate_fail(self):
        for mutation in ('probe','metadata','source','candidate'):
            with self.subTest(mutation=mutation):
                exe,built,metadata=self.bundle()
                if mutation=='probe':exe.with_suffix('.cdb').write_bytes(b'Substituted probe\r\n')
                elif mutation=='metadata':metadata['probe_sha256']='f'*64
                elif mutation=='source':metadata['source_hashes']={'wrong-source':'f'*64}
                else:exe.write_bytes(b'Substituted candidate')
                if mutation in ('metadata','source'):
                    path=exe.with_suffix('.candidate.json');path.write_text(json.dumps(metadata),encoding='utf-8')
                    built['prepared_matrix']['candidate_manifest']['sha256']=tool.matrix.digest(path)
                    built['prepared_matrix']['artifact_sha256'][path.name]=tool.matrix.digest(path)
                with patch.object(tool.matrix.runtime,'verify_hd_sources'),self.assertRaises(ValueError):
                    tool.raw_observation_context(exe,built)

    def test_probe_artifacts_and_loaded_source_snapshot_are_rechecked(self):
        exe,built,_=self.bundle()
        with patch.object(tool.matrix.runtime,'verify_hd_sources'):
            context=tool.raw_observation_context(exe,built)
            exe.with_suffix('.cdb').write_bytes(b'Changed after initial source authentication')
            with self.assertRaisesRegex(ValueError,'artifact changed'):tool.audit_raw_observation_context(context)
            with patch.object(self.raw,'current_source_hashes',return_value={}):
                with self.assertRaisesRegex(ValueError,'source snapshot differs'):tool.audit_raw_observation_context(context)
        with patch.object(self.raw,'ROOT',self.out),self.assertRaisesRegex(ValueError,'calling checkout'):
            tool.raw_observation_context(exe,built)

    def test_atomic_complete_retention_keeps_undecorated_observation_and_independent_index(self):
        value,context,binding=self.capture();report={}
        row=tool.retain_raw_observation(self.out,'map-before-plan',context,binding,report,captured=value)
        self.assertTrue(row['index_committed']);self.assertTrue(row['raw_replay_passed'])
        self.assertFalse(row['passed']);self.assertTrue(all(row[key] is False for key in self.raw.FALSE_CLAIMS))
        directory=Path(row['path'])
        self.assertEqual(set(path.name for path in directory.iterdir()),
                         {'raw.json','observation.json','replay.json','index.json'})
        index=self.raw.decode_capture((directory/'index.json').read_bytes())
        self.assertEqual(self.raw.digest(index),row['index_sha256'])
        self.assertEqual(index['binding'],binding)
        for name,artifact in index['artifacts'].items():
            self.assertEqual(tool.matrix.digest(directory/name),artifact['sha256'])
            self.assertEqual((directory/name).stat().st_size,artifact['bytes'])
            self.assertEqual((directory/name).stat().st_nlink,1)
        observation=self.raw.decode_capture((directory/'observation.json').read_bytes())
        self.assertEqual(observation,value['observation']);self.assertNotIn('native_phase',observation)
        self.assertEqual([call.kwargs['scratch_bytes'] for call in self.guard.call_args_list],
                         [tool.RAW_OBSERVATION_SCRATCH]*5)
        self.assertEqual(self.guard.call_args_list[0].kwargs['phase'],'before-raw-retention-directory')

    def test_partial_retention_commits_failed_raw_reads_and_never_complete_schema(self):
        value,context,binding=self.capture();report={}
        partial=dict(schema=self.raw.PARTIAL_SCHEMA,binding=binding,
            events=value['raw_capture']['events'][:-1],observation_complete=False,
            **{key:False for key in self.raw.FALSE_CLAIMS})
        row=tool.retain_raw_observation(self.out,'map-before-plan',context,binding,report,
                                      partial=partial,error='Synthetic failed read')
        self.assertTrue(row['index_committed']);self.assertFalse(row['observation_complete'])
        self.assertFalse(row['raw_replay_passed'])
        directory=Path(row['path']);self.assertFalse((directory/'observation.json').exists())
        retained=self.raw.decode_capture((directory/'raw.json').read_bytes())
        self.assertEqual(retained,partial)
        replay=self.raw.decode_capture((directory/'replay.json').read_bytes())
        self.assertEqual(replay['failures'],['Synthetic failed read'])
        self.assertTrue(all(replay[key] is False for key in self.raw.FALSE_CLAIMS))

    def test_tampered_complete_capture_is_retained_but_replay_cannot_pass(self):
        value,context,binding=self.capture()
        value['observation']['snapshot']['sequence']=True
        row=tool.retain_raw_observation(self.out,'map-before-plan',context,binding,{},captured=value)
        self.assertTrue(row['index_committed']);self.assertFalse(row['raw_replay_passed'])

    def test_reserve_and_total_allowance_fail_before_retention_directory(self):
        value,context,binding=self.capture()
        with patch.object(tool,'require_hidden_disk_reserve',side_effect=ValueError('Synthetic reserve failure')):
            with self.assertRaisesRegex(ValueError,'reserve failure'):
                tool.retain_raw_observation(self.out,'map-before-plan',context,binding,{},captured=value)
        self.assertFalse((self.out/'raw-observations').exists())
        with self.assertRaisesRegex(ValueError,'32MiB allowance'):
            tool.retain_raw_observation(self.out,'map-before-plan',context,binding,
                {'raw_observation_bytes':tool.RAW_OBSERVATION_ALLOWANCE},captured=value)
        self.assertFalse((self.out/'raw-observations').exists())

    def test_write_reserve_failure_leaves_uncommitted_diagnostics_without_index(self):
        value,context,binding=self.capture();report={}
        with patch.object(tool,'require_hidden_disk_reserve',side_effect=[None,ValueError('Write reserve failed')]):
            with self.assertRaisesRegex(ValueError,'Write reserve failed'):
                tool.retain_raw_observation(self.out,'map-before-plan',context,binding,report,captured=value)
        self.assertFalse(report['raw_observations'][0]['index_committed'])
        self.assertFalse((Path(report['raw_observations'][0]['path'])/'index.json').exists())

    def test_collisions_escape_reparse_and_interrupted_atomic_publish_are_rejected(self):
        value,context,binding=self.capture();report={}
        tool.retain_raw_observation(self.out,'map-before-plan',context,binding,report,captured=value)
        before={path.name:path.read_bytes() for path in (self.out/'raw-observations/map-before-plan').iterdir()}
        with self.assertRaises(FileExistsError):
            tool.retain_raw_observation(self.out,'map-before-plan',context,binding,report,captured=value)
        self.assertEqual(before,{path.name:path.read_bytes() for path in (self.out/'raw-observations/map-before-plan').iterdir()})
        for location,name in ((tool.matrix.ROOT,'map-before-plan'),(self.out,'../escaping')):
            with self.assertRaises(ValueError):
                tool.retain_raw_observation(location,name,context,binding,{},captured=value)
        with patch.object(tool.Path,'is_symlink',return_value=True),self.assertRaisesRegex(ValueError,'reparse'):
            tool.retain_raw_observation(self.out,'map-before-select',context,binding,report,captured=value)
        directory=self.out/'interrupted';directory.mkdir()
        with patch.object(tool.os,'link',side_effect=OSError('Interrupted exclusive publication')):
            with self.assertRaisesRegex(OSError,'Interrupted'):
                tool._atomic_raw_bytes(directory,'index.json',b'{}')
        self.assertFalse((directory/'index.json').exists())
        self.assertEqual(len(list(directory.glob('.pending-*'))),1)

    def test_hidden_only_cli_is_additive_and_dry_run_launches_nothing(self):
        with patch.object(sys,'argv',['test','--retain-raw-observations','--prepared-small-world-candidate','not-executed.exe']), \
                patch.object(tool,'run') as run,redirect_stdout(io.StringIO()):
            self.assertEqual(tool.main(),0)
        run.assert_not_called()
        with patch.object(sys,'argv',['test','--retain-raw-observations','--mode','foreground-diagnostic']), \
                redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):tool.main()

    def test_resealed_launcher_bundle_and_legacy_cli_are_rejected_only_when_opted_in(self):
        exe,built,metadata=self.bundle()
        provenance=built.pop('prepared_matrix');built['launcher_build']=provenance
        exe.write_bytes(b'Consistently resealed substituted executable')
        exe.with_suffix('.cdb').write_bytes(b'Consistently resealed substituted probe\r\n')
        built['candidate_sha256']=tool.matrix.digest(exe)
        metadata['candidate_sha256']=built['candidate_sha256']
        metadata['probe_sha256']=tool.matrix.digest(exe.with_suffix('.cdb'))
        manifest=exe.with_suffix('.candidate.json');manifest.write_text(json.dumps(metadata),encoding='utf-8')
        provenance['candidate_manifest']['sha256']=tool.matrix.digest(manifest)
        provenance['artifact_sha256']={path.name:tool.matrix.digest(path)
                                      for path in (exe,manifest,exe.with_suffix('.cdb'))}
        with self.assertRaisesRegex(ValueError,'independently reconstructed'):
            tool.raw_observation_context(exe,built)
        for flags in (['--retain-raw-observations'],['--retain-raw-observations','--prepared-build','receipt.json']):
            with patch.object(sys,'argv',['test',*flags]),redirect_stderr(io.StringIO()), \
                    patch.object(tool,'run') as run,self.assertRaises(SystemExit):tool.main()
            run.assert_not_called()


if __name__=='__main__':unittest.main(verbosity=2)
