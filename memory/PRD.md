# AquaSense — Irrigação automática residencial

## Problema original
Manter e evoluir o AquaSense para controlar irrigação residencial por Arduino, corrigindo os fluxos e trocando respostas prontas por assistência contextual.

## Decisões de arquitetura
- React com navegação interna, FastAPI e MongoDB via variáveis existentes.
- Programações, estado do timer, configurações do Arduino e histórico contextual persistidos no backend.
- Assistente usa Emergent LLM Key gerenciada com respostas em streaming.
- Clima regional usa endpoint público de previsão enquanto a integração meteorológica Google aguarda credencial/protocolo específico.

## Personas
- Morador sem conhecimento técnico que quer acompanhar e cuidar do jardim com segurança.

## Requisitos principais
- Timer manual com início, pausa, retomada e encerramento.
- Programações por dias, horário, duração e estado.
- Configuração/teste de Arduino na rede local.
- Clima contextual, estados claros e assistente em português.

## Implementado — 2026-02-12
- Painel AquaSense completo com nova paleta azul/preto/branco e logotipo Aqua.
- APIs e telas de irrigação, programação, clima, assistente e conexão Arduino.
- Timer manual com elapsed/resumed_at congelando corretamente ao pausar.
- Feedback de carregamento, erro, vazio, conexão e confirmação nos fluxos principais.
- Suite regressiva backend (5/5) e UI (timer, pausa, stop, mobile) 100% ok.

## Implementado — 2026-10-27
- Umidade ao vivo (GET /sensors do Arduino), alerta de chuva com confirmação antes de regar, resumo diário.
- Resumo semanal (automático aos domingos, botão nos outros dias), fuso America/Sao_Paulo.
- Modo economia (rega pela metade com umidade >= limite, dispensada com limite+15).
- Protocolo HTTP do Arduino documentado; comandos POST /valve enviados em iniciar/pausar/retomar/encerrar.
- Login com email/senha (JWT em cookie httpOnly, refresh, bloqueio após 5 tentativas, admin criado automaticamente); dados isolados por conta.
- Central de avisos: o Arduino relata problemas via POST /api/device/report (X-Device-Token); falhas de válvula/sensor geram avisos automáticos; sino + toast + notificação do navegador.
- Testes: 21/21 no backend, 100% nos fluxos de frontend.

## Backlog priorizado
- P0: testar com o Arduino real (endpoints /health, /sensors, /valve).
- P1: tela de "esqueci minha senha" com envio de email (hoje o link só aparece no log do servidor).
- P1: avisos por email/WhatsApp, além dos avisos dentro do app.
- P1: integração de clima do Google quando houver credencial.
- P2: zonas/canteiros separados, histórico visual de umidade.