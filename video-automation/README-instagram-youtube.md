# Automação YouTube — Marketing no Instagram

Automação isolada do canal de marketing no Instagram. Este projeto fica isolado no repositório público youtube-instagram-automacao. Não contém código do site nem automações dos outros canais.

## Canal e agenda

- Canal: https://www.youtube.com/channel/UCohMWgbxtcAyp8HBFVIdNrQ
- 10 publicações diárias no horário de São Paulo: 08:30, 10:00, 11:30, 13:00, 14:30, 16:00, 17:30, 19:00, 20:30 e 22:00.
- Conteúdo educativo original sobre perfil, Reels, conteúdo, métricas e marketing.
- Descrição inclui https://www.agenciamkt.top/
- Narração pt-BR, legendas SRT, vídeo 1920x1080, thumbnail 1280x720 e metadados SEO.

## Segurança e ativação

O workflow fica desativado até a variável do repositório `ENABLE_YOUTUBE_INSTAGRAM` ser definida como `true`.

Configure em Settings → Secrets and variables → Actions → Secrets:
- `YOUTUBE_CLIENT_ID`
- `YOUTUBE_CLIENT_SECRET`
- `YOUTUBE_REFRESH_TOKEN_INSTAGRAM`

O refresh token deve ser obtido com a mesma aplicação OAuth e ter autorização de publicação no canal UCohMWgbxtcAyp8HBFVIdNrQ. O fato de os canais usarem o mesmo e-mail Google não compartilha automaticamente os Secrets entre repositórios e não garante que um token selecionou o canal correto. O uploader consulta os canais autorizados e interrompe a execução se o canal esperado não estiver acessível.

Em Settings → Secrets and variables → Actions → Variables, configure:
- `ENABLE_YOUTUBE_INSTAGRAM=true`

Não copie tokens para arquivos, código, commits ou mensagens. Não é necessário configurar nada no repositório VivaLeve para esta automação.

## Execução manual

Em Actions → YouTube — Marketing e crescimento no Instagram → Run workflow, informe um slot de 1 a 10. A opção de publicação pública permanece sujeita à validação do token e do canal.

## Proteção contra repetição

O gerador usa um catálogo editorial local e IDs de conteúdo. O uploader grava marcadores de publicação no GitHub Releases deste próprio repositório para evitar duplicações. A validação automatizada não publica vídeos.

## Limites

A agenda representa tentativas automáticas de geração/publicação, não garantia de 10 vídeos entregues: dependências, credenciais, cotas e eventuais restrições do YouTube podem interromper uma execução. Cada upload só é considerado concluído quando o YouTube retorna o ID do vídeo.
