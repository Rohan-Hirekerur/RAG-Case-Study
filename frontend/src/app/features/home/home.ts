import { ChangeDetectionStrategy, Component } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { RouterLink } from '@angular/router';

import { STAGE_GROUPS, stagesInGroup } from '../../core/stages';
import { MarkdownDoc } from '../../shared/markdown-doc/markdown-doc';

interface ModeCard {
  path: string;
  icon: string;
  title: string;
  description: string;
  phase: number;
}

@Component({
  selector: 'app-home',
  imports: [MarkdownDoc, MatButtonModule, MatIconModule, RouterLink],
  templateUrl: './home.html',
  styleUrl: './home.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Home {
  protected readonly groups = STAGE_GROUPS;
  protected readonly stagesIn = stagesInGroup;
  protected readonly modes: ModeCard[] = [
    {
      path: '/inspector',
      icon: 'frame_inspect',
      title: 'Pipeline Inspector',
      description: 'Upload a document, ask a question, and step through what each stage produced.',
      phase: 1,
    },
    {
      path: '/experiments',
      icon: 'science',
      title: 'Experiments',
      description: 'Score whole pipelines on known answers and find where evidence gets lost.',
      phase: 9,
    },
    {
      path: '/stories',
      icon: 'auto_stories',
      title: 'Story mode',
      description: 'Guided enterprise scenarios that fix one stage at a time.',
      phase: 12,
    },
  ];
}
