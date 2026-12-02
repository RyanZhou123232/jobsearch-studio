# Prompt log

## Original workflow

Ryan wrote the JobSearch workflow before this Studio project, including collection and ranking, automated application handling, and workflow orchestration. Codex assisted with the new Studio dashboard, phone interface, integration adapter, and verification. The original JobSearch checkout was used as a dependency.

## Initial integration

Tool used: OpenAI Codex desktop. Codex inspected the existing JobSearch source and created the initial API, CLI integration, web dashboard, Expo client, and tests.

User prompt, verbatim:

> 我觉得没问题，那你觉得我们现在怎么做。我觉得可以先在你这个项目路径下面开一个file。这个file的路径编排你自己做，你觉得怎么方便管理怎么来。然后基本上就是复现现在jobsearch的能力，然后加上手机端和web的前端。

## Dashboard iteration

Tool used: OpenAI Codex desktop. Codex wired the dashboard to the original engine through a project-local adapter and added shared batch and inbox data.

User prompt, verbatim:

> 原本的投递逻辑应该是他自己会去 workspace啊那些地方抓岗位，抓到了岗位之后他进行一些简单的判断，然后打分，排名最高的他就会比如说进来五十个，然后他就先投，从最高的开始投。然后投完了之后他会有这个每周的update,比如说你有这个新的，你有这个新的信息，你有新的OA，你有新的什么，然后他就会给你update一下。大概是这么一个逻辑。你前端如果能够接上，然后他现在在做的是每天update完了之后他会update我的那个Excel嘛。Essentially如果你能把前端接上那几个feature，就是你把前端接上我的前端比如说点击刷新，对吧？然后或者说我说今天前端一上来之后，我说run,它就会马上去run前面的抓岗位、查重，然后排名。然后先取假设我们说n等于50吧，它就会先把这个最符合我要求的，然后呢排名最高的前50个岗位列出来，对吧？这就是我hit run,它就会list出来50个岗位。然后这里面比如说我取前15个，然后我点投递，它就会自己开始投。投完了之后，投递信息的update，对吧？你这个岗位投了怎么样？它会维护我的Excel。每一次它维护Excel的时候，它也会发一个信息发到前端，就说OK，这个岗位投递好了。然后有一个简单的 tracker。大概就这样子，前端就这些内容就行了。这个是网页版的前端，然后手机版的前端我其实还没有想好。你可以想想怎么做。但是我们先不用，你先不用把它做出来，我们先讨论逻辑嘛，对吧？前后端我感觉就是这么些东西。这个其实也很简单，你不要做得太复杂。前端就是一个类似于一个dashboard的一个作用就可以了

> 没问题，你直接按你的这个想法改，改完 debug一下就行。然后有一个非常重要的事情就是你等会改的 code一定一定你要改的方式是把我的那一个后端，我的那个后端那些代码在我电脑的 document路径下面的那个本地的代码。你不要改那里面的代码。你把它们复制一份，就你要用的地方，用的部分你复制一份，复制到你的本，你的那个这个 project的路径下面。或者另外一个方法，就是你如果不需要改任何后端的内容，你只是需要用 API请求它，对吧？需要它给你输出，然后需要它给你 update文档什么的。那你就在你的这个 document,你的这个 project下面,你只做一个前端界面。然后你每次去 request这个后端,对吧？那 request的逻辑你可以自己写。好吧？无论如何要保证一个 baseline就是你不要改我本地 job search那个 file里面的任何代码

## Live integration and UI review

Tool used: OpenAI Codex desktop. Ryan tested the dashboard and the Expo app on an iPhone. Codex adjusted the dashboard, imported a sanitized mailbox sample, and packaged an isolated public demo with fictional data.

User prompts, verbatim:

> 1）不用这个token 2）那我要咋跟grok沟通呢。我让他把所有的log传到我本地吗还是咋样

> 不用，这些信息都不要。你只要放重要的信息就行。same logic apply to整个前端。这种太细节的额都不要写。

> ok我觉得现在没啥问题。然后我们测试一下手机端
